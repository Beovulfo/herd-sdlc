"""Test files written before the red run are frozen (issue #420): weakening one later refuses `herd done` unless a
`--test-change` note gives the reason. An existing test whose assertion values were rewritten is refused too (#439)."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import run_herd

TWO = "def test_a():\n    assert f(1) == 2\n    assert f(2) == 4\n"


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)


class RedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            sh(self.root, "git", *cmd)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_old.py").write_text("def test_old():\n    assert g() == 1\n")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "c")

    def tearDown(self):
        self.tmp.cleanup()

    def herd(self, *args):
        return run_herd(self.root, *args)

    def write(self, name, text):
        (self.root / name).write_text(text)

    def task(self):
        """A quick task whose designer wrote tests/test_new.py before the red run."""
        self.assertEqual(self.herd("init", "t", "goal", "--quick", "grep -qx good result").returncode, 0)
        self.write("tests/test_new.py", TWO)
        self.herd("verify")
        self.assertIn("tests/test_new.py", herd._state(herd._dir(self.root, "t") / "red-tests.json", {}))

    def done(self):
        self.write("result", "good\n")
        p = self.herd("verify")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return self.herd("done")

    def test_weakened_after_red_is_refused(self):
        self.task()
        self.write("tests/test_new.py", "def test_a():\n    assert f(1) == 2\n")
        p = self.done()
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("tests/test_new.py was weakened since the red run (1 check line removed", p.stderr)

    def test_skip_added_after_red_is_refused(self):
        self.task()
        self.write("tests/test_new.py", "import pytest\n@pytest.mark.skip\n" + TWO)
        p = self.done()
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("1 skip added", p.stderr)

    def test_note_lets_it_pass(self):
        self.task()
        self.write("tests/test_new.py", "def test_a():\n    assert f(1) == 2\n")
        self.herd("note", "--test-change", "tests/test_new.py::test_a: f(2) is out of scope for this goal, so only f(1) stays")
        p = self.done()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_added_assertions_pass(self):
        self.task()
        self.write("tests/test_new.py", TWO + "    assert f(3) == 6\n")
        p = self.done()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_test_file_written_after_red_is_free(self):
        self.assertEqual(self.herd("init", "t", "goal", "--quick", "grep -qx good result").returncode, 0)
        self.herd("verify")
        self.write("tests/test_late.py", TWO)
        self.write("tests/test_late.py", "def test_a():\n    assert f(1) == 2\n")
        p = self.done()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_existing_assertion_rewritten_is_refused(self):  # issue #439: same count, other values
        self.assertEqual(self.herd("init", "t", "goal", "--quick", "grep -qx good result").returncode, 0)
        self.herd("verify")
        self.write("tests/test_old.py", "def test_old():\n    assert g() == 2\n")
        p = self.done()
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("existing test file tests/test_old.py was weakened since `herd init`", p.stderr)

    def test_red_tests_file_is_guarded_state(self):
        self.task()
        self.write("result", "good\n")
        self.herd("verify")
        (herd._dir(self.root, "t") / "red-tests.json").write_text("{}")
        p = self.herd("done")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("red-tests.json", p.stderr)


if __name__ == "__main__":
    unittest.main()
