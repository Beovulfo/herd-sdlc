"""Lessons kept as tests (issue #423): `herd note --fixed ... --check` is run by every verify, a failing one refuses
`herd done`, and the report lists fixed notes with no test. Herd writes nothing outside .herd/."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import run_herd


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)


class Fixed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            sh(self.root, "git", *cmd)
        (self.root / "README.md").write_text("x")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "c")
        self.assertEqual(run_herd(self.root, "init", "t", "goal", "--quick", "grep -qx good result").returncode, 0)
        run_herd(self.root, "verify")
        (self.root / "result").write_text("good\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_fixed_check_runs_and_guards_done(self):
        p = run_herd(self.root, "note", "--fixed", "empty lines were kept", "--check", "! grep -qx '' result")
        self.assertEqual(p.returncode, 0, p.stderr)
        run_herd(self.root, "note", "--fixed", "the header was lost")
        run_herd(self.root, "verify")
        ev = herd.load_evidence(self.root, "t")
        self.assertEqual([(x["text"], x["status"]) for x in ev["fixed_checks"]], [("empty lines were kept", "passing")])
        text = herd.report(ev, herd.load_notes(self.root, "t"))
        self.assertIn("Fixed with a test: empty lines were kept (passing)", text)
        self.assertIn("Fixed without a test (add one with", text)
        self.assertIn("the header was lost", text)
        before = set(sh(self.root, "git", "status", "--porcelain", "--ignored").stdout.split())
        (self.root / "result").write_text("good\n\n")  # the bug is back
        run_herd(self.root, "verify")
        p = run_herd(self.root, "done")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn('the check of fixed note "empty lines were kept" fails', p.stderr)
        after = set(sh(self.root, "git", "status", "--porcelain", "--ignored").stdout.split())
        self.assertEqual(after, before)  # nothing written outside .herd/

    def test_fixed_note_logged_after_verify_makes_evidence_stale(self):
        run_herd(self.root, "verify")
        run_herd(self.root, "note", "--fixed", "x", "--check", "false")
        p = run_herd(self.root, "done")
        self.assertEqual(p.returncode, 1)
        self.assertIn("stale", p.stderr)

    def test_check_still_refused_on_other_kinds(self):
        p = run_herd(self.root, "note", "--found", "x", "--check", "true")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("--check goes with --attack (or --fixed", p.stderr)


if __name__ == "__main__":
    unittest.main()
