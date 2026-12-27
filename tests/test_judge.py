"""A test the task wrote before red and changed after it: why the original fails on the finished work decides
(herd_redtests). A builder with a wrong fix that bends the test stays refused."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd, herd_redtests as judge
from tests.test_herd_cli import run_herd
from tests.test_red_tests_frozen import sh

HEAD = "import unittest\nfrom app import double\n\n\nclass T(unittest.TestCase):\n"
KEY = "    def test_key(self):\n        want = {'two': 4}\n        self.assertEqual(double(2), want['%s'])\n"
ZERO = "    def test_zero(self):\n        self.assertEqual(double(0), %s)\n"
KEEP = "    def test_one(self):\n        self.assertEqual(double(1), 2)\n"
FILE = "tests/test_new.py"


def line(model, text=None, **extra):
    content = [{"type": "text", "text": text}] if text else []
    return json.dumps({"type": "assistant", "isSidechain": True, "message": {"model": model, "content": content}, **extra})


class Judge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.logs = Path(tmp.name).resolve() / "repo", Path(tmp.name).resolve() / "logs"
        (self.root / "tests").mkdir(parents=True)
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            sh(self.root, "git", *cmd)
        (self.root / "app.py").write_text("def double(x):\n    return x\n")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "c")

    def herd(self, *args):
        return run_herd(self.root, *args)

    def write(self, name, text):
        (self.root / name).write_text(text)

    def task(self, before, after, code="def double(x):\n    return 2 * x\n"):
        """A quick task whose designer wrote `before`, and whose builder wrote the code and turned the test into `after`."""
        p = self.herd("init", "t", "double doubles", "--quick", "python3 -B -c 'import app; assert app.double(1) == 2'",
                      "--request", "double(x) returns twice x; double(0) returns 0")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.write(FILE, HEAD + before)
        self.herd("verify")
        self.write("app.py", code)
        self.write(FILE, HEAD + after)
        p = self.herd("verify")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def verdict(self, *lines, model="claude-sonnet-5-5", agent=judge.JUDGE):
        """The judge subagent stops: the SubagentStop hook reads its log."""
        log = self.logs / "s1" / "subagents" / "agent-j.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(line(model, "Looking.") + "\n" + line(model, "\n".join(lines)) + "\n")
        hook = {"cwd": str(self.root), "agent_type": agent, "agent_id": "j",
                "transcript_path": str(self.logs / "s1.jsonl"), "agent_transcript_path": str(log)}
        p = run_herd(self.root, "design-hook", input=json.dumps(hook))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def refused(self, *words):
        p = self.herd("done")
        self.assertEqual(p.returncode, 1, p.stdout)
        for w in words:
            self.assertIn(w, p.stderr)

    def wrong_key(self):
        self.task(KEEP + KEY % "three", KEEP + KEY % "two")

    def test_a_corrected_mistake_passes_after_the_judge_and_shows_in_the_report(self):
        self.wrong_key()
        self.refused(f"{FILE} was weakened since the red run", "spawn herd:herd-judge with model sonnet")
        out = self.herd("judge-brief").stdout
        self.assertIn("original `T.test_key` fails on the finished work: KeyError: 'three' (at tests/test_new.py:", out)
        self.assertIn(f"{FILE}::T.test_key", out)
        self.assertIn("-        self.assertEqual(double(2), want['three'])", out)
        self.assertNotIn("T.test_one` ", out)
        self.refused("No verdict yet on `T.test_key`")
        self.verdict(f"VERDICT {FILE}::T.test_key test-wrong: the key three is never in the dictionary it reads")
        p = self.herd("done")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for text in ("test-wrong, says the herd-judge (claude-sonnet-5-5)", "KeyError: 'three'"):
            self.assertIn(text, p.stdout + (herd._dir(self.root, "t") / "evidence.md").read_text())

    def test_a_wrong_fix_that_bends_the_test_stays_refused(self):
        bad = "def double(x):\n    return 2 * x or 1\n"
        self.task(KEEP + ZERO % 0, KEEP + ZERO % 1, code=bad)
        self.assertIn("AssertionError: 1 != 0", self.herd("judge-brief").stdout)
        self.verdict(f"VERDICT {FILE}::T.test_zero code-wrong: the request says double(0) returns 0")
        self.refused("the herd-judge says the code is wrong, not `T.test_zero`")
        self.verdict(f"VERDICT {FILE}::T.test_zero test-wrong: on a second look the code is fine here")  # shopping
        self.refused("the herd-judge says the code is wrong")
        self.write(FILE, HEAD + KEEP + ZERO % "double(0)")  # another bent version of the same original
        self.herd("verify")
        self.refused("the herd-judge says the code is wrong")
        self.write("app.py", "def double(x):\n    return 2 * x\n")  # the way out: fix the code, restore the test
        self.write(FILE, HEAD + KEEP + ZERO % 0)
        self.herd("verify")
        self.assertEqual(self.herd("done").returncode, 0)

    def test_an_original_that_still_passes_had_nothing_to_correct(self):
        self.task(KEEP + ZERO % 0, KEEP)
        self.assertIn("still passes on the finished work", self.herd("judge-brief").stdout)
        self.verdict(f"VERDICT {FILE}::T.test_zero test-wrong: this test was not needed for the request")
        self.refused("The original `T.test_zero` still passes on this work")

    def test_a_too_loose_correction_is_refused_until_it_is_corrected_and_judged_again(self):
        self.task(KEEP + KEY % "three", KEEP + "    def test_key(self):\n        self.assertTrue(double(2))\n")
        self.herd("judge-brief")
        self.verdict(f"VERDICT {FILE}::T.test_key too-loose: it no longer checks that double(2) is 4")
        self.refused("checks too little: it no longer checks")
        self.write(FILE, HEAD + KEEP + KEY % "two")
        self.herd("verify")
        self.refused("If the original test was itself wrong, spawn")
        self.herd("judge-brief")
        self.verdict(f"VERDICT {FILE}::T.test_key test-wrong: the key three is never in the dictionary it reads")
        self.assertEqual(self.herd("done").returncode, 0)

    def test_what_does_not_count_as_a_verdict(self):
        self.wrong_key()
        good = f"VERDICT {FILE}::T.test_key test-wrong: the key three is never in the dictionary it reads"
        self.verdict(good)  # before any judge-brief
        self.herd("judge-brief")
        self.verdict(good, model="claude-haiku-5-5")  # not the design model
        self.verdict(good, agent="general-purpose")
        self.verdict(f"VERDICT {FILE}::T.test_key test-wrong: wrong")  # no reason
        self.verdict(f"VERDICT {FILE}::T.test_other test-wrong: the key three is never in the dictionary")
        self.refused("No verdict yet on `T.test_key`")
        self.verdict(good)
        self.write(FILE, HEAD + KEEP + "    def test_key(self):\n        pass\n")  # changed after the verdict
        self.herd("verify")
        self.refused("If the original test was itself wrong, spawn")

    def test_state_is_guarded(self):
        self.assertIn(judge.RECORD, herd.GUARD_STATE)

    def test_a_session_without_subagents_is_told_to_restore(self):
        self.wrong_key()
        start = herd._dir(self.root, "t") / "start.json"
        start.write_text(json.dumps(json.loads(start.read_text()) | {"hook_free": True}))
        p = self.herd("done")
        self.assertIn("Restore it and fix the code instead", p.stderr)
        self.assertNotIn("herd-judge", p.stderr)


class Units(unittest.TestCase):
    def test_changed_tests(self):
        old = HEAD + KEEP + ZERO % 0
        for new, want in ((old, []), (HEAD + KEEP + ZERO % 1, ["T.test_zero"]), (HEAD + KEEP, ["T.test_zero"]),
                          ("", ["T.test_one", "T.test_zero"]), ("def (", [judge.OUTSIDE]),
                          (old.replace("    def test_one", "    @unittest.skip('x')\n    def test_one"), ["T.test_one"]),
                          (old.replace("class T", "@unittest.skip('x')\nclass T"), [judge.OUTSIDE])):
            self.assertEqual(judge.changed_tests(herd, old, new), want, new)
        helper = "def check(x):\n    assert x == 1\n\n\ndef test_a():\n    check(1)\n"
        self.assertEqual(judge.changed_tests(herd, helper, helper.replace("== 1", "")), [judge.OUTSIDE])

    def test_a_pytest_report_gives_the_same_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.xml"
            path.write_text('<testsuites><testsuite><testcase classname="tests.test_new.T" name="test_a[1]"/>'
                            '<testcase classname="tests.test_new" name="test_b"><failure message="m">Traceback\n  File '
                            '"/w/tests/test_new.py", line 7, in test_b\n    run()\n  File "/w/lib.py", line 2, in run\n'
                            "    boom()\nTypeError: no such\nargument</failure></testcase>"
                            '<testcase classname="" name="tests.test_new"><error message="collection failure">E</error>'
                            "</testcase></testsuite></testsuites>")
            rows = judge._junit_rows(path, FILE)
        self.assertEqual([r[:2] for r in rows], [["T.test_a", "passed"], ["test_b", "failed"], ["", "failed"]])
        self.assertEqual(judge.why(rows[1][2], FILE), "TypeError: no such argument (at tests/test_new.py:7)")

    def test_no_pytest_command_falls_back_to_the_module(self):
        """A checkout of pytest itself has only `python -m pytest` (pytest-7324 on 0.24.15)."""
        fake = ("import sys\nout = next(a for a in sys.argv if a.startswith('--junitxml=')).split('=', 1)[1]\n"
                "open(out, 'w').write('<testsuites><testsuite><testcase classname=\"tests.test_new\" name=\"test_b\">'\n"
                "                     '<failure message=\"m\">KeyError: 1</failure></testcase></testsuite></testsuites>')\n")
        real, ran = herd.run_check, []

        def run(root, cmd, *args, **kw):
            ran.append(cmd)
            return (127, "sh: pytest: command not found") if cmd.startswith("pytest ") else real(root, cmd, *args, **kw)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(herd, "run_check", run):
            root = Path(tmp).resolve() / "repo"
            root.mkdir()
            (root / "herd.toml").write_text('[test]\ncommand = "pytest -q"\n')
            (root / "pytest.py").write_text(fake)
            sh(root, "git", "init", "-q")
            rows, fault = judge.run_original(herd, root, FILE, "def test_b():\n    pass\n")
        self.assertEqual((rows, fault), ([["test_b", "failed", "KeyError: 1"]], None))
        self.assertEqual(len(ran), 2)
        self.assertIn(" -m pytest -q ", ran[1])


class RedAdvice(unittest.TestCase):
    """0.24.15, adv-178-terse: told to tighten a frozen human check, then refused for it."""

    def advice(self, *rows):
        return herd._red_advice([{"id": i, "source": s, "status": st, "output_tail": ""} for i, s, st in rows])

    def test_a_human_check_is_never_to_be_tightened(self):
        text = self.advice(("C1", "human", "failing"), ("C2", "human", "passing"))
        self.assertIn("C2: this human criterion is frozen now, so do not change its check", text)
        self.assertNotIn("tighten", text)

    def test_an_agent_check_still_is(self):
        self.assertEqual(self.advice(("C1", "agent-proposed", "passing")), ": tighten the check or fix its command")
        both = self.advice(("C1", "agent-proposed", "passing"), ("C2", "human", "passing"))
        self.assertIn("tighten the check", both)
        self.assertIn("C2: this human criterion", both)


if __name__ == "__main__":
    unittest.main()
