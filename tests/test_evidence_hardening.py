"""Evidence after the end-to-end review (0.23.5): `herd done` never passes on a tree the checks were not run on
(outside git, inside a submodule or nested repository, an attack logged after verify), and broken state files
give a message, not a traceback."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import herd

HERD = str(Path(herd.__file__))


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)


def herd_cli(cwd, *args):
    return sh(cwd, sys.executable, HERD, *args)


class Quick(unittest.TestCase):
    git = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        if self.git:
            for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
                sh(self.root, "git", *cmd)
            (self.root / "README.md").write_text("x")
            sh(self.root, "git", "add", "-A")
            sh(self.root, "git", "commit", "-q", "-m", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, check, build):
        self.assertEqual(herd_cli(self.root, "init", "t", "goal", "--quick", check).returncode, 0)
        herd_cli(self.root, "verify")  # red
        build()
        p = herd_cli(self.root, "verify")
        self.assertIn("1 passing", p.stdout + p.stderr)

    def assertNotDone(self, why):
        p = herd_cli(self.root, "done")
        self.assertNotEqual(p.returncode, 0, p.stdout)
        self.assertIn(why, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)


class OutsideGit(Quick):
    git = False

    def test_an_edit_after_verify_is_stale(self):
        f = self.root / "f"
        self.start("grep -q good f", lambda: f.write_text("good"))
        f.write_text("bad")
        self.assertNotDone("stale")


class NestedRepository(Quick):
    def test_an_edit_inside_a_nested_repository_is_stale(self):
        inner = self.root / "inner"
        inner.mkdir()
        sh(inner, "git", "init", "-q")
        (inner / "f").write_text("x")
        self.start("grep -q good inner/f", lambda: (inner / "f").write_text("good"))
        (inner / "f").write_text("bad")
        self.assertNotDone("stale")


class AttackAfterVerify(Quick):
    def test_an_attack_note_logged_after_verify_is_stale(self):
        f = self.root / "f"
        self.start("grep -q good f", lambda: f.write_text("good"))
        ev = herd.load_evidence(self.root, "t")
        self.assertFalse(herd._stale(self.root, "t", ev))
        herd.add_note(self.root, "t", "tried", "collision", attack="collision", check="false")
        self.assertTrue(herd._stale(self.root, "t", ev))


class BrokenState(Quick):
    def test_bad_bytes_from_a_check_are_kept(self):
        self.start("printf '\\377\\376 x\\n'; test -f n", lambda: (self.root / "n").touch())

    def test_a_timed_out_check_stops_its_children(self):
        marker = self.root / "late"
        code, out = herd.run_check(self.root, f"(sleep 1; touch {marker}) & sleep 30", 0.3)
        self.assertEqual((code, out), (None, "timeout after 0.3s"))
        subprocess.run(["sleep", "1.3"])
        self.assertFalse(marker.exists())

    def test_broken_files_give_messages(self):
        f = self.root / "f"
        self.start("grep -q good f", lambda: f.write_text("good"))
        d = herd._dir(self.root, "t")
        notes = (d / "notes.jsonl").read_text() if (d / "notes.jsonl").exists() else ""
        (d / "notes.jsonl").write_text(notes + '{"kind": "found", "te\n')
        self.assertNotDone("line")
        (d / "notes.jsonl").write_text(notes)
        for bad in ("{}", "[1]", "{not json"):
            (d / "evidence.json").write_text(bad)
            self.assertNotDone("herd verify")
            self.assertNotIn("Traceback", herd_cli(self.root, "status").stderr)

    def test_bad_task_shapes_are_refused(self):
        for task in ({"goal": "g", "criteria": "x"}, {"goal": "g", "criteria": ["x"]}):
            self.assertIn("criteria must be [[criteria]] tables", herd.validate_task(task))
        crit = {"id": "C1", "text": "t", "source": "human", "check": "true"}
        for bad in ("2", -1, 0, True):
            self.assertIn("C1: timeout_s must be a number of seconds above 0",
                          herd.validate_task({"goal": "g", "criteria": [dict(crit, timeout_s=bad)]}))
        self.assertEqual(herd.validate_task({"goal": "g", "criteria": [dict(crit, timeout_s=2.5)]}), [])


if __name__ == "__main__":
    unittest.main()
