"""Break it on purpose (issue #422): `herd verify --counter` runs the checks with the task's code put back as at
`herd init`, in a copy. A check that still passes does not show the change; at high risk `herd done` refuses it."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import run_herd


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)


class Counter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            sh(self.root, "git", *cmd)
        (self.root / "app.py").write_text("def f():\n    return 1\n")

    def tearDown(self):
        self.tmp.cleanup()

    def herd(self, *args):
        return run_herd(self.root, *args)

    def task(self, check, toml=None):
        if toml:
            (self.root / "herd.toml").write_text(toml)
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "c")
        self.assertEqual(self.herd("init", "t", "goal", "--quick", check).returncode, 0)
        self.herd("verify")  # red
        (self.root / "flag").write_text("")
        (self.root / "app.py").write_text("def f():\n    return 2  # the change\n")
        p = self.herd("verify")
        self.assertIn("1 passing", p.stdout)

    def test_genuine_check_fails_without_the_change(self):
        self.task('python3 -c "import app; assert app.f() == 2"')
        content = herd.task_content(self.root, "t")
        p = self.herd("verify", "--counter")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("C1 fails without it", p.stdout)
        rec = herd._state(herd._dir(self.root, "t") / "counter.json", {})
        self.assertEqual((rec["reverted"], rec["passes_without"]), (["app.py"], []))
        self.assertEqual(herd.task_content(self.root, "t"), content)  # the working tree is untouched
        self.assertEqual((self.root / "app.py").read_text(), "def f():\n    return 2  # the change\n")
        self.assertEqual(self.herd("done").returncode, 0)

    def test_check_that_does_not_show_the_change_is_listed(self):
        self.task('test -f flag && python3 -c "import app"')
        p = self.herd("verify", "--counter")
        self.assertIn("C1 passes without the change", p.stdout)
        p = self.herd("done")  # medium risk: listed in the report, not refused
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("Pass without the change (`herd verify --counter`): C1",
                      (herd._dir(self.root, "t") / "evidence.md").read_text())

    def test_refused_at_high_risk(self):
        self.task('test -f flag && python3 -c "import app"', toml='[floor]\nhigh = ["app.py"]\n')
        self.herd("verify", "--counter")
        ev = herd.load_evidence(self.root, "t")
        self.assertEqual(ev["risk"]["effective"], "high")
        self.assertIn("C1 passes with the task's code put back", herd.counter_lines(self.root, "t", ev)[0])
        p = self.herd("done")
        self.assertEqual(p.returncode, 1)
        self.assertIn("C1 passes with the task's code put back", p.stderr)

    def test_needs_fresh_evidence(self):
        self.task('python3 -c "import app; assert app.f() == 2"')
        (self.root / "app.py").write_text("def f():\n    return 2  # the change, edited\n")
        p = self.herd("verify", "--counter")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("run `herd verify` first", p.stderr)


if __name__ == "__main__":
    unittest.main()
