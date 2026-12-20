"""`herd resume-brief` and supervise retries (issue #384): a task an earlier session left unfinished is resumed from
Herd's saved state, read-only, or refused with one line when that is not safe. tests/supervise_agent.py is the agent."""
import json
import subprocess
import unittest

from scripts import herd, herd_supervise
from tests import test_herd_cli as T
from tests import test_supervise as S
from tests.supervise_agent import TOML


def tree(root):
    """Every file under .herd with its bytes: what a read-only command must leave as it was."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted((root / ".herd").rglob("*")) if p.is_file()}


class Base(S.Base):
    def start(self):
        self.task(TOML, attacks=True)

    def brief(self, *args):
        return T.run_herd(self.root, "resume-brief", *args)


class TestCrash(Base):
    """An agent killed with SIGKILL after `herd init` and one verify is restarted from the brief and completes."""

    def test_crash_then_resume(self):
        r = herd_supervise.run(herd, self.root, S.agent("crash") + ["{prompt}"], attempts=2,
                               stdio=subprocess.DEVNULL, prompt="build the greeting")
        self.assertEqual((r["verdict"], len(r["attempts"])), ("complete", 2), r["problems"])
        self.assertEqual(r["attempts"][0]["signal"], 9)
        prompt = (self.root / "prompt-2").read_text()
        self.assertIn("Resume Herd task t1", prompt)
        self.assertIn("Do not run `herd init`", prompt)
        self.assertIn("C1: fresh, failing", prompt)
        self.assertEqual((self.root / "prompt-1").read_text(), "build the greeting")


class TestStale(Base):
    """A file edited after the verify is listed as stale, and the task is not treated as done."""

    def test_stale(self):
        self.start()
        (self.root / "greet.txt").write_text("hello")
        T.run_herd(self.root, "verify")
        (self.root / "greet.txt").write_text("changed")
        before = tree(self.root)
        p = self.brief()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("C1: stale, passing", p.stdout)
        self.assertIn("evidence is stale", p.stdout)
        self.assertIn("Next: fix the open problems", p.stdout)
        self.assertEqual(tree(self.root), before)

    def test_fresh_and_passing(self):
        self.start()
        (self.root / "greet.txt").write_text("hello")
        T.run_herd(self.root, "verify")
        p = self.brief("t1")
        self.assertIn("C1: fresh, passing", p.stdout)
        self.assertIn("Next: `herd done`", p.stdout)

    def test_no_verify_yet(self):
        self.start()
        p = self.brief()
        self.assertIn("Step reached: design", p.stdout)


class TestRefused(Base):
    """Wrong branch, cancelled, done or lost state: one line, exit 1, nothing written."""

    def refused(self, needle):
        before = tree(self.root)
        p = self.brief("t1")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertEqual(p.stdout, "")
        self.assertEqual(len(p.stderr.strip().splitlines()), 1, p.stderr)
        self.assertIn(needle, p.stderr)
        self.assertEqual(tree(self.root), before)

    def test_wrong_branch(self):
        self.start()
        T.git(self.root, "switch", "-q", "-c", "elsewhere")
        self.refused("git switch herd/t1")

    def test_cancelled(self):
        self.start()
        herd.cancel_task(self.root, "t1", "stop")
        self.refused("cancelled")

    def test_done(self):
        self.start()
        (self.root / "greet.txt").write_text("hello")
        T.run_herd(self.root, "verify")
        self.assertEqual(T.run_herd(self.root, "done").returncode, 0)
        self.refused("herd reopen t1")

    def test_lost_start(self):
        self.start()
        (herd._dir(self.root, "t1") / "start.json").unlink()
        self.refused("lost or unreadable")

    def test_unreadable_evidence(self):
        self.start()
        (herd._dir(self.root, "t1") / "evidence.json").write_text("{not json")
        self.refused("lost or unreadable")

    def test_base_commit_gone(self):
        self.start()
        path = herd._dir(self.root, "t1") / "start.json"
        start = json.loads(path.read_text())
        start["head"] = "0" * 40
        path.write_text(json.dumps(start))
        self.refused("is gone")


if __name__ == "__main__":
    unittest.main()
