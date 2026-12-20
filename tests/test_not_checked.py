"""The "Not checked by Herd" line (issue #426): every final report, evidence.md and PR body names what no check can
show, and lists the changed files under `[floor] high` paths."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd
from tests.test_herd_cli import run_herd


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)


class NotChecked(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            sh(self.root, "git", *cmd)
        (self.root / "README.md").write_text("x")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "c")

    def tearDown(self):
        self.tmp.cleanup()

    def test_high_files_listed(self):
        (self.root / "herd.toml").write_text('[floor]\nhigh = ["auth/**"]\n')
        risk = herd.risk_of(self.root, {"risk": "low"}, ["auth/Login.py", "README.md"])
        self.assertEqual(risk["high_files"], ["auth/Login.py"])
        line = herd.not_checked_line({"risk": risk})
        self.assertEqual(line, "Not checked by Herd: whether it is worth building, UI and UX, maintainability, "
                               "security; changed high-risk files to review: auth/Login.py")

    def test_none_listed_without_high_files(self):
        risk = herd.risk_of(self.root, {"risk": "low"}, ["README.md"])
        self.assertNotIn("high_files", risk)
        self.assertNotIn("review", herd.not_checked_line({"risk": risk}))

    def test_in_every_report(self):
        self.assertEqual(run_herd(self.root, "init", "t", "goal", "--quick", "grep -qx good result").returncode, 0)
        run_herd(self.root, "verify")
        (self.root / "result").write_text("good\n")
        run_herd(self.root, "verify")
        p = run_herd(self.root, "done")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("Not checked by Herd: whether it is worth building", p.stdout)
        self.assertIn("Not checked by Herd: whether it is worth building",
                      (herd._dir(self.root, "t") / "evidence.md").read_text())
        with mock.patch.object(herd, "_branch", return_value="herd/t"):
            body = herd.pr_body(self.root, "t")
        self.assertIn("## Not checked by Herd\n\nWhether it is worth building, UI and UX", body)


if __name__ == "__main__":
    unittest.main()
