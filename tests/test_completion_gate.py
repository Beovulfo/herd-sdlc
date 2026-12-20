"""The completion gate (0.24.2): `herd done` passes only on proven work. Zero-test and all-skipped checks prove
nothing (#410), a quick task needs red on the check it finishes with (#411), lost red-first state is refused at done
(#414), `herd status` tells verified from done (#418), and an "n/a:" reason is not a check command (#335)."""
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from scripts import herd

HERD = str(Path(herd.__file__))
PY = sys.executable


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)


def herd_cli(cwd, *args):
    return sh(cwd, PY, HERD, *args)


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            sh(self.root, "git", *cmd)
        (self.root / "README.md").write_text("x")
        self.commit()

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self):
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "c")

    def write(self, name, text):
        (self.root / name).write_text(text)

    def quick(self, check, red=True):
        self.assertEqual(herd_cli(self.root, "init", "t", "goal", "--quick", check).returncode, 0)
        if red:
            herd_cli(self.root, "verify")

    def green(self):
        p = herd_cli(self.root, "verify")
        self.assertIn("1 passing", p.stdout + p.stderr)

    def done(self):
        p = herd_cli(self.root, "done")
        self.assertNotIn("Traceback", p.stderr)
        return p.returncode, p.stdout + p.stderr

    def assertDone(self):
        rc, out = self.done()
        self.assertEqual(rc, 0, out)

    def assertNotDone(self, why):
        rc, out = self.done()
        self.assertNotEqual(rc, 0, out)
        self.assertIn(why, out)


SKIPPED = "import unittest\nclass T(unittest.TestCase):\n    @unittest.skip('x')\n    def test_a(self): pass\n"
MIXED = SKIPPED + "    def test_b(self): pass\n"
EMPTY = "import unittest\nunittest.TextTestRunner().run(unittest.TestSuite())\n"


class ZeroTests(Gate):
    """#410: an empty or all-skipped run passes its check but proves nothing."""

    def run_case(self, test_file, runner):
        self.write("test_s.py", test_file)
        self.commit()
        self.quick(f"test -f result && {PY} {runner}")
        self.write("result", "x")
        self.green()

    def test_an_empty_suite_is_refused(self):
        self.run_case(EMPTY, "test_s.py")
        self.assertNotDone("C1 ran zero tests")

    def test_an_all_skipped_suite_is_refused(self):
        self.run_case(SKIPPED, "-m unittest test_s")
        self.assertNotDone("C1 ran zero tests (or skipped every test it found)")

    def test_mixed_passed_and_skipped_is_proven(self):
        self.run_case(MIXED, "-m unittest test_s")
        self.assertDone()

    def test_a_plain_assertion_is_proven(self):
        self.quick("grep -qx good result")
        self.write("result", "good\n")
        self.green()
        self.assertDone()

    def test_runner_outputs(self):
        only_skips = ["Ran 1 test in 0.0s\n\nOK (skipped=1)\n", "====== 2 skipped in 0.01s ======\n",
                      "Tests:       3 skipped, 3 total\n"]
        some_ran = ["Ran 2 tests in 0.0s\n\nOK (skipped=1)\n", "=== 1 passed, 1 skipped in 0.01s ===\n",
                    "Tests:       1 skipped, 1 passed, 2 total\n", "Ran 3 tests\nOK\n"]
        for out in only_skips:
            self.assertTrue(herd.ran_zero_tests(out), out)
        for out in some_ran:
            self.assertFalse(herd.ran_zero_tests(out), out)

    def test_no_criterion_proven(self):
        ev = {"results": [{"id": "C1", "status": "unchecked", "text": "t"}]}
        with unittest.mock.patch.object(herd, "load_evidence", return_value=ev), \
                unittest.mock.patch.object(herd, "_stale", return_value=False), \
                unittest.mock.patch.object(herd, "load_notes", return_value=[]), \
                unittest.mock.patch.object(herd, "added_tests_failing", return_value=[]), \
                unittest.mock.patch.object(herd, "weakened_lines", return_value=[]):
            self.assertIn("no criterion is proven", " ".join(herd.problems(self.root, "t")))


class QuickRed(Gate):
    """#411: the quick route finishes only on the check that failed at the first verify."""

    def test_already_green_is_refused(self):
        self.write("result", "good\n")
        self.commit()
        self.quick("grep -qx good result")
        self.green()
        self.assertNotDone("C1 did not fail at the first verify")

    def test_already_green_with_a_late_red_note_passes(self):
        self.write("result", "good\n")
        self.commit()
        self.quick("grep -qx good result")
        herd_cli(self.root, "note", "--late-red", "the request was already met before any change")
        self.green()
        self.assertDone()

    def test_a_check_swapped_after_red_is_refused(self):
        self.quick("grep -qx good result")
        task = self.root / ".herd/tasks/t/task.toml"
        task.write_text(task.read_text().replace("grep -qx good result", "test -f README.md"))
        self.green()
        self.assertNotDone("C1 changed its check after the first verify")

    def test_red_then_green_passes(self):
        self.quick("grep -qx good result")
        self.write("result", "good\n")
        self.green()
        self.assertDone()

    def test_a_red_record_without_ids_refuses_only_when_nothing_failed(self):
        ev = {"results": [{"id": "C1", "status": "passing"}]}
        self.assertEqual(herd._quick_red_lines(dict(ev, red={"failed": 1, "total": 1})), [])
        self.assertTrue(herd._quick_red_lines(dict(ev, red={"failed": 0, "total": 1})))


class LostState(Gate):
    """#414: red.json and frozen.json lost or changed after verify are refused at done, never rebuilt."""

    def setUp(self):
        super().setUp()
        self.quick("grep -qx good result")
        self.write("result", "good\n")
        self.green()

    def test_lost_red(self):
        (self.root / ".herd/tasks/t/red.json").unlink()
        self.assertNotDone("red.json")
        herd_cli(self.root, "verify")  # a new verify does not record a red run from the finished code
        self.assertFalse((self.root / ".herd/tasks/t/red.json").exists())
        self.assertNotDone("red.json")

    def test_lost_frozen(self):
        (self.root / ".herd/tasks/t/frozen.json").unlink()
        self.assertNotDone("frozen.json")

    def test_changed_frozen(self):
        frozen = self.root / ".herd/tasks/t/frozen.json"
        frozen.write_text(frozen.read_text().replace("grep -qx good result", "true"))
        self.assertNotDone("frozen.json")

    def test_lost_start_is_stale(self):
        (self.root / ".herd/tasks/t/start.json").unlink()
        self.assertNotDone("stale")

    def test_untouched_state_passes(self):
        self.assertDone()


class Status(Gate):
    """#418: status says verified until herd done passed, and applies done's rules."""

    def line(self):
        out = herd_cli(self.root, "status", "t").stdout
        return next(x for x in out.splitlines() if x.startswith(("done:", "verified:", "not done:")))

    def test_uncommitted_work_with_pull_requests_on(self):
        self.write("herd.toml", "[pr]\nopen = true\n")
        self.commit()
        self.quick("grep -qx good result")
        self.write("result", "good\n")
        self.green()
        self.assertTrue(self.line().startswith("not done: commit the work first"))

    def test_verified_then_done(self):
        self.quick("grep -qx good result")
        self.write("result", "good\n")
        self.green()
        self.assertTrue(self.line().startswith("verified:"))
        self.assertDone()
        self.assertTrue(self.line().startswith("done:"))


class NaCheck(Gate):
    """#335: `--check "n/a: ..."` is a reason, not a command."""

    def test_refused_with_the_right_form(self):
        self.assertEqual(herd_cli(self.root, "init", "t", "goal").returncode, 0)
        p = herd_cli(self.root, "note", "--tried", "--attack", "collision", "--check", "n/a: one per run", "n/a")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('herd note --tried --attack collision "n/a: <reason>"', p.stderr)
        self.assertFalse((self.root / ".herd/tasks/t/notes.jsonl").exists())
        p = herd_cli(self.root, "note", "--tried", "--attack", "collision", "n/a: one entry per run")
        self.assertEqual(p.returncode, 0, p.stderr)


if __name__ == "__main__":
    unittest.main()
