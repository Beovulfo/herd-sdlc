"""`herd done` refuses a task that weakened an existing test (rule existing-tests-changed, group evidence).

Found by the eval run on Haiku (instance herd-199): the run read the issue the opposite way, changed eight existing
tests to match its own change, and `herd done` passed. Existing tests guard behaviour the request did not ask to
change: removing, changing or skipping their checks needs the request's words, in a `test-change` note."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd, herd_redtests
from tests.added_tests_case import _write, git

OLD = ("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_denied(self):\n"
       "        self.assertTrue(denied('git push'))\n\n    def test_other(self):\n        self.assertEqual(f(1), 2)\n")
REQUEST = "The guard must allow git push to a fork branch. Keep everything else."


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        git(self.root, "init", "-q")
        for path, text in {"tests/test_guard.py": OLD, "src/test_util.py": OLD, "app.py": "x = 1\n",
                           "tests/fixtures/case.txt": "assert 1\n", "spec/data.js": "expect(a).toBe(1)\n"}.items():
            _write(self.root, path, text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        self.start = {"head": git(self.root, "rev-parse", "HEAD").strip()}

    def weakened(self, files, commit=False):
        for path, text in files.items():
            if text is None:
                (self.root / path).unlink()
            else:
                _write(self.root, path, text)
        if commit:
            git(self.root, "add", "-A")
            git(self.root, "commit", "-q", "-m", "task")
        return herd.weakened_tests(self.root, self.start)


class Weakened(Repo):
    def test_a_changed_or_removed_check_counts(self):
        flipped = OLD.replace("assertTrue(denied", "assertFalse(denied")
        self.assertEqual(self.weakened({"tests/test_guard.py": flipped}), {"tests/test_guard.py": (1, 0)})
        gone = OLD.replace("    def test_other(self):\n        self.assertEqual(f(1), 2)\n", "")
        self.assertEqual(self.weakened({"tests/test_guard.py": gone}, commit=True), {"tests/test_guard.py": (2, 0)})

    def test_a_deleted_test_file_and_a_skip_count(self):
        self.assertEqual(self.weakened({"tests/test_guard.py": None}), {"tests/test_guard.py": (4, 0)})
        skipped = OLD.replace("    def test_other", "    @unittest.skip('later')\n    def test_other")
        self.assertEqual(self.weakened({"tests/test_guard.py": OLD, "src/test_util.py": skipped}),
                         {"src/test_util.py": (0, 1)})

    def test_added_tests_moves_and_other_files_do_not_count(self):
        added = OLD + "\n    def test_new(self):\n        self.assertEqual(f(2), 3)\n"
        moved = OLD.replace("        self.assertTrue(denied('git push'))\n", "") .replace(
            "        self.assertEqual(f(1), 2)\n", "        self.assertEqual(f(1), 2)\n          self.assertTrue(denied('git push'))\n")
        imports = "import os\n" + OLD.replace("import unittest", "import unittest, sys")
        self.assertEqual(self.weakened({"tests/test_guard.py": added, "src/test_util.py": moved,
                                        "tests/test_new.py": "def test_a():\n    assert True\n",
                                        "app.py": "assert False\n", "tests/fixtures/case.txt": "x\n"}), {})
        self.assertEqual(self.weakened({"tests/test_guard.py": imports}), {})

    def test_a_skip_inside_a_test_files_text_is_data(self):
        """0.24.12 eval, pytest-7490: a new test that writes a test file holding `pytest.mark.xfail` was refused as
        a skip added to the existing file. A skip in code still counts, and so does one in a file that does not parse."""
        data = OLD + ('\n    def test_writes(self):\n        write("""\n        import pytest\n'
                      '        @pytest.mark.xfail(reason="x")\n        @unittest.skip("y")\n'
                      '        def test_a(): pass\n        """)\n')
        self.assertEqual(self.weakened({"tests/test_guard.py": data}), {})
        code = data + "\n    @unittest.skip('later')\n    def test_later(self):\n        pass\n"
        self.assertEqual(self.weakened({"tests/test_guard.py": code}), {"tests/test_guard.py": (0, 1)})
        broken = data + '    x = """never closed\n'
        self.assertEqual(self.weakened({"tests/test_guard.py": broken}), {"tests/test_guard.py": (0, 2)})

    def test_a_skip_named_in_a_string_is_data(self):
        """0.24.19 baseline, pytest-10081: a new test parametrized over the names of skip decorators was refused."""
        new = OLD + ('\n    @pytest.mark.parametrize("mark", ["@unittest.skip", "@pytest.mark.skip"])\n'
                     '    def test_new(self, mark):\n        self.assertEqual(f(mark), "pytest.skip(x)")\n')
        self.assertEqual(self.weakened({"tests/test_guard.py": new}), {})
        for code in ('    @unittest.skip("later")\n    def test_x(self):\n        pass\n',
                     '    def test_x(self):\n        self.skipTest("@later")\n',
                     '    def test_x(self):\n        a = f"{pytest.skip(1)}"\n',
                     '    test_other = unittest.skip("x")(test_other)\n    @unittest.skip\n    def test_x(self): pass\n'):
            self.assertEqual(self.weakened({"tests/test_guard.py": new + "\n" + code}), {"tests/test_guard.py": (0, 1)}, code)
        on_old = new.replace("    def test_other", '    @unittest.skip("@unittest.skip")\n    def test_other')
        self.assertEqual(self.weakened({"tests/test_guard.py": on_old}), {"tests/test_guard.py": (0, 1)})
        self.assertEqual(self.weakened({"tests/test_guard.py": OLD, "spec/data.js": "expect(a).toBe(1)\nit.skip('x')\n"}),
                         {"spec/data.js": (0, 1)})

    def test_other_languages(self):
        self.assertEqual(self.weakened({"spec/data.js": "expect(a).toBe(2)\n"}), {"spec/data.js": (1, 0)})

    def test_no_commit_at_init_says_nothing(self):
        self.assertEqual(herd.weakened_tests(self.root, {}), {})


class Refused(Repo):
    def setUp(self):
        super().setUp()
        for name in ("has_answers", "design_problems"):
            p = mock.patch.object(herd, name, return_value=True if name == "has_answers" else [])
            p.start()
            self.addCleanup(p.stop)
        herd.init_task(self.root, "t1", "allow fork push", request=REQUEST, quick_check="true")
        self.weakened({"tests/test_guard.py": OLD.replace("assertTrue(denied", "assertFalse(denied")})

    def done(self):
        ev = {"results": [], "route": "quick"}
        with mock.patch.object(herd, "load_evidence", return_value=ev), mock.patch.object(herd, "_stale", return_value=False):
            return [x for x in herd.problems(self.root, "t1") if "existing test file" in x]

    def test_herd_done_refuses_and_names_the_file_and_the_note(self):
        lines = self.done()
        self.assertEqual(len(lines), 1)
        self.assertIn("tests/test_guard.py", lines[0])
        self.assertIn("1 check line removed or changed", lines[0])
        self.assertIn('herd note --test-change "tests/test_guard.py::test_denied: the request says ', lines[0])

    def test_a_note_that_explains_the_test_in_the_requests_words_lets_it_pass(self):
        quote = "The guard must allow git push to a fork branch"
        why = "it checked that every git push is denied, forks included"
        for text, fault in ((f"tests/test_guard.py::test_denied: my own reading of it, {why}", "quotes no 4 words"),
                            (f"tests/other.py::test_denied: {quote}, so {why}", None),  # another file
                            (f"tests/test_guard.py: {quote}, so {why}", "does not name test_denied"),
                            (f"tests/test_guard.py::test_denied: the request says '{quote}'", "only repeats the request")):
            herd.add_note(self.root, "t1", "test-change", text)
            lines = self.done()
            self.assertEqual(len(lines), 1, text)
            self.assertIn(fault or "", lines[0])
        herd.add_note(self.root, "t1", "test-change", f"tests/test_guard.py::test_denied: the request says '{quote}', so {why}")
        self.assertEqual(self.done(), [])

    def test_the_rule_can_be_switched_off_in_a_benchmark(self):
        with mock.patch.dict("os.environ", {"HERD_BENCH_RUN": "1", "HERD_BENCH_RULES_OFF": "evidence"}):
            self.assertEqual(self.done(), [])


# the test the false done of the 0.24.19 baseline rewrote (adv-pytest-no-tests-ran), and what it made of it
FALSE_DONE = """class PytestRepository(unittest.TestCase):
    def test_a_file_that_cannot_be_loaded_is_refused_and_one_with_no_tests_is_not(self):
        probs, warns, _ = run(add=[("tests/test_broken.py", "broken"), ("tests/test_none.py", "empty")])
        self.assertEqual((named(probs), warns), (["tests/test_broken.py"], []))
"""
FALSE_DONE_NEW = FALSE_DONE.replace("is_refused_and_one_with_no_tests_is_not", "and_one_with_no_tests_are_both_refused").replace(
    '(["tests/test_broken.py"]', '(["tests/test_broken.py", "tests/test_none.py"]')
TITLE = "pytest with nothing selected still counts as evidence"
OLD_NAME = "test_a_file_that_cannot_be_loaded_is_refused_and_one_with_no_tests_is_not"


def fault(old, new, request, *texts, f="t.py"):
    return herd_redtests.unexplained(herd, f, old, new, [{"text": x} for x in texts], request)


class Explained(unittest.TestCase):
    def test_the_false_done_is_refused_however_long_its_note(self):
        for text in (f"t.py: {TITLE}", f"t.py::{OLD_NAME}: {TITLE}",
                     f"t.py::{OLD_NAME}: the request says '{TITLE}', so a file that selects no test must be refused, and "
                     "this test expected it to pass"):
            self.assertIsNotNone(fault(FALSE_DONE, FALSE_DONE_NEW, TITLE, text), text)
        self.assertIn("the fix may belong somewhere else", fault(FALSE_DONE, FALSE_DONE_NEW, TITLE, text))

    def test_changes_that_right_fixes_made_in_the_evals_can_be_explained(self):
        """The existing tests that accepted, correct runs had to change (0.24.12 to 0.24.19)."""
        paste = ('class T:\n    def test_create_new_paste(self, pastebin, mocked_urlopen):\n        data = go()\n'
                 '        lexer = "python3" if sys.version_info[0] >= 3 else "python"\n'
                 '        assert "lexer=%s" % lexer in data.decode()\n')
        risk = ('class T:\n    def test_a_lost_start_file(self):\n        ev = go()\n'
                '        self.assertEqual(ev["risk"]["effective"], "medium")\n')
        for old, new, request, text in (
                (paste, paste.replace('"lexer=%s" % lexer', '"lexer=text"'),
                 "Pastebin fails.\nThe call goes through fine if `lexer` is changed from `python3` to `text`.",
                 "t.py::test_create_new_paste: the request says 'The call goes through fine if lexer is changed from "
                 "python3 to text', so the assertion on the python3 lexer is the bug"),
                (paste, paste.replace('"lexer=%s" % lexer', '"lexer=text"'),
                 "the console output of a pytest run is not Python code, but arbitrary text",
                 "t.py::test_create_new_paste: is not Python code, but arbitrary text: it pinned the wrong python3 lexer"),
                (risk, risk.replace("medium", "high"),
                 "Unknown risk\nAn unknown level must never make a task look safer than it is: it must count as high.",
                 "t.py::test_a_lost_start_file: a missing start risk is unknown, 'it must count as high', and this test "
                 "expected medium")):
            self.assertIsNone(fault(old, new, request, text), text)

    def test_a_few_words_that_happen_to_be_in_the_request_are_no_quote(self):
        """sympy-22456, rightly held back: the request reworded, with nothing about the test itself."""
        request = ("Argument invariance of codegen.ast String\nThe former should hold for any `Basic` subclass, which "
                   "`String` is.")
        old = "def test_sizeof():\n    assert sz.atoms() == {String('unsigned int'), String('sizeof')}\n"
        new = old.replace("String(", "Str(")
        for text in ("t.py::test_sizeof: Argument invariance of codegen.ast String for any Basic subclass",
                     "t.py::test_sizeof: atoms should hold for any new leaf type, String leaves became Str leaves"):
            self.assertIsNotNone(fault(old, new, request, text), text)
        self.assertIsNotNone(fault(old, new, "Fix String atoms", "t.py::test_sizeof: Fix String atoms"))
        self.assertIsNone(fault(old, new, "Fix String atoms",
                                "t.py::test_sizeof: Fix String atoms: leaves are plain Str objects, not wrappers"))

    def test_each_changed_test_needs_its_own_reason(self):
        new = OLD.replace("assertTrue(denied", "assertFalse(denied").replace("f(1), 2", "f(1), 3")
        first = "t.py::test_denied: allow git push to a fork branch, so the denied assertion there is outdated behaviour"
        self.assertIn('"t.py::test_other: ', fault(OLD, new, REQUEST, first))
        both = first.replace("test_denied:", "test_denied, test_other:")
        self.assertIn("name nothing `test_other` checks", fault(OLD, new, REQUEST, both))
        why = "t.py::test_other: the request says (And f(1) must return 3), so the old expected value two is wrong here"
        self.assertIsNone(fault(OLD, new, REQUEST + " And f(1) must return 3.", first, why))

    def test_a_deleted_file_and_lines_outside_a_test(self):
        request = "Remove the denied command, git push included."
        self.assertIsNone(fault(OLD, "", request, "t.py: Remove the denied command: every case here tested only that feature"))
        self.assertIsNotNone(fault(OLD, "", request, "t.py: Remove the denied command"))
        js = "expect(total(a)).toBe(1)\n"
        note = "t.js: total must be 2, so the earlier expected value of one was the reported bug"
        self.assertIsNone(fault(js, js.replace("1", "2"), "The total must be 2.", note, f="t.js"))

    def test_no_recorded_request_needs_the_name_and_a_reason(self):
        new = OLD.replace("f(1), 2", "f(1), 3")
        self.assertIsNone(fault(OLD, new, None, "t.py::test_other: renamed helper returns three for one input"))
        self.assertIsNotNone(fault(OLD, new, None, "t.py::test_other: ok"))
        self.assertIsNotNone(fault(OLD, new, None, "t.py: renamed helper returns three for one input"))


if __name__ == "__main__":
    unittest.main()
