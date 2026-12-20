"""Declared typecheck and build (issue #428): `herd verify` runs the commands herd.toml [environment] declares, the
report shows them, and `herd done` refuses while one fails. Projects that declare neither see no change."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import run_herd


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)


class Declared(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            sh(self.root, "git", *cmd)
        (self.root / "README.md").write_text("x")

    def tearDown(self):
        self.tmp.cleanup()

    def green(self, toml=None):
        if toml:
            (self.root / "herd.toml").write_text(toml)
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "c")
        self.assertEqual(run_herd(self.root, "init", "t", "goal", "--quick", "grep -qx good result").returncode, 0)
        run_herd(self.root, "verify")
        (self.root / "result").write_text("good\n")
        return run_herd(self.root, "verify")

    def test_failing_typecheck_refuses_done(self):
        self.green('[environment]\ntypecheck = "test -f typed"\nbuild = "true"\n')
        ev = herd.load_evidence(self.root, "t")
        self.assertEqual([(x["name"], x["status"]) for x in ev["declared"]],
                         [("typecheck", "failing"), ("build", "passing")])
        self.assertIn("Declared checks: typecheck `test -f typed` failing, build `true` passing", herd.report(ev))
        p = run_herd(self.root, "done")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("the declared typecheck `test -f typed` fails (exit 1)", p.stderr)
        (self.root / "typed").write_text("")
        run_herd(self.root, "verify")
        p = run_herd(self.root, "done")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_nothing_declared_no_change(self):
        p = self.green()
        self.assertEqual(p.returncode, 0)
        ev = herd.load_evidence(self.root, "t")
        self.assertNotIn("declared", ev)
        self.assertNotIn("Declared checks", herd.report(ev))
        self.assertEqual(run_herd(self.root, "done").returncode, 0)


if __name__ == "__main__":
    unittest.main()
