"""Flaky checks (issue #421): a check whose status flips on unchanged work is marked flaky, `herd done` refuses it
until a fixed note gives the cause, and a status change that follows a work change is not a flake."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import run_herd

FLIP = "test -f {f} && rm {f} || {{ touch {f}; false; }}"  # fails, then passes, then fails: state outside the work


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)


class Flaky(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            sh(self.root, "git", *cmd)
        self.state = tempfile.TemporaryDirectory()
        self.flip = FLIP.format(f=Path(self.state.name) / "flip")
        (self.root / "README.md").write_text("x")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "c")

    def tearDown(self):
        self.tmp.cleanup()
        self.state.cleanup()

    def herd(self, *args):
        return run_herd(self.root, *args)

    def test_flip_on_same_work_is_flaky(self):
        self.assertEqual(self.herd("init", "t", "goal", "--quick", f"grep -qx good result && {{ {self.flip}; }}").returncode, 0)
        self.herd("verify")  # red: no result yet
        (self.root / "result").write_text("good\n")
        self.herd("verify")  # fails (the flip file was absent)
        p = self.herd("verify", "--fresh")  # passes on the same work
        self.assertIn("C1 is flaky", p.stdout)
        ev = herd.load_evidence(self.root, "t")
        self.assertEqual(list(ev["flaky"]), ["C1"])
        self.assertIn("Flaky checks (passed and failed on the same work): C1", herd.report(ev))
        p = self.herd("done")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("C1 passed and failed on the same work (flaky)", p.stderr)
        self.herd("note", "--fixed", "C1: the check kept state in a file between runs")
        p = self.herd("done")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_status_change_after_a_work_change_is_not_flaky(self):
        self.assertEqual(self.herd("init", "t", "goal", "--quick", "grep -qx good result").returncode, 0)
        self.herd("verify")
        (self.root / "result").write_text("bad\n")
        self.herd("verify")
        (self.root / "result").write_text("good\n")
        self.herd("verify")
        self.herd("verify", "--fresh")
        self.assertNotIn("flaky", herd.load_evidence(self.root, "t"))
        self.assertEqual(self.herd("done").returncode, 0)


if __name__ == "__main__":
    unittest.main()
