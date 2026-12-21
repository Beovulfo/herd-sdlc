"""`herd done` refuses a task that weakened an existing test (rule existing-tests-changed, group evidence).

Found by the eval run on Haiku (instance herd-199): the run read the issue the opposite way, changed eight existing
tests to match its own change, and `herd done` passed. Existing tests guard behaviour the request did not ask to
change: removing, changing or skipping their checks needs the request's words, in a `test-change` note."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd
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
        self.assertIn('herd note --test-change "tests/test_guard.py: ', lines[0])

    def test_a_note_quoting_the_request_lets_it_pass(self):
        herd.add_note(self.root, "t1", "test-change", "tests/test_guard.py: my own reading of it")
        self.assertEqual(len(self.done()), 1)  # not the request's words
        herd.add_note(self.root, "t1", "test-change", "tests/other.py: The guard must allow git push to a fork branch")
        self.assertEqual(len(self.done()), 1)  # another file
        herd.add_note(self.root, "t1", "test-change", "tests/test_guard.py: The guard must allow git push to a fork branch")
        self.assertEqual(self.done(), [])

    def test_the_rule_can_be_switched_off_in_a_benchmark(self):
        with mock.patch.dict("os.environ", {"HERD_BENCH_RUN": "1", "HERD_BENCH_RULES_OFF": "evidence"}):
            self.assertEqual(self.done(), [])

    def test_the_note_needs_a_reason_without_a_request(self):
        note = {"text": "tests/test_guard.py: renamed the helper"}
        self.assertTrue(herd.test_change_ok(note, "tests/test_guard.py", None))
        self.assertFalse(herd.test_change_ok({"text": "tests/test_guard.py: ok"}, "tests/test_guard.py", None))


if __name__ == "__main__":
    unittest.main()
