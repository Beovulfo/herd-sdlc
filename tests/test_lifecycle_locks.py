"""Lifecycle locks (issue #431, and the sequential cases of #417): `herd done` never completes a cancelled task, never
clears another task's .herd/active, two overlapping inits in one checkout leave one task, and a cancel that lands
while `herd done` runs wins. The TLA+ model (tests/tla) checks the same safeguards on every interleaving."""
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd
from tests.test_herd_cli import run_herd


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)


class Locks(unittest.TestCase):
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

    def herd(self, *args):
        return run_herd(self.root, *args)

    def active(self):
        return herd.active_slug(self.root)

    def verified(self, slug):
        """A quick task, red first, then green."""
        self.assertEqual(self.herd("init", slug, "goal", "--quick", f"grep -qx good {slug}.txt").returncode, 0)
        self.herd("verify")
        (self.root / f"{slug}.txt").write_text("good\n")
        p = self.herd("verify")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def evidence(self, slug):
        return herd._dir(self.root, slug) / "evidence.md"

    def test_done_then_reopen_passes(self):  # the controls: normal completion, and a deliberate reopen
        self.verified("a")
        p = self.herd("done")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIsNone(self.active())
        self.assertEqual(self.herd("reopen", "a").returncode, 0)
        self.assertEqual(self.active(), "a")
        p = self.herd("done")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIsNone(self.active())

    def test_repeated_done_keeps_the_next_tasks_pointer(self):
        self.verified("a")
        self.assertEqual(self.herd("done").returncode, 0)
        self.assertEqual(self.herd("init", "b", "goal b", "--quick", "true").returncode, 0)
        p = self.herd("done", "a")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.active(), "b")

    def test_done_refuses_a_cancelled_task(self):
        self.verified("a")
        self.assertEqual(self.herd("cancel", "a", "--reason", "wrong goal").returncode, 0)
        p = self.herd("done", "a")
        self.assertEqual(p.returncode, 1)
        self.assertIn("a cancelled task cannot be done", p.stderr)
        self.assertFalse(self.evidence("a").exists())
        self.assertTrue((herd._dir(self.root, "a") / "cancelled").is_file())

    def test_cancel_during_done_wins(self):
        self.verified("a")
        real = herd.done_problems

        def cancelled_while_checking(*a, **kw):  # the cancel lands while done runs its checks
            probs = real(*a, **kw)
            herd.cancel_task(self.root, "a", "stop")
            return probs
        with mock.patch.object(herd, "done_problems", cancelled_while_checking):
            p = self.herd("done")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("was cancelled", p.stderr)
        self.assertFalse(self.evidence("a").exists())
        self.assertTrue((herd._dir(self.root, "a") / "cancelled").is_file())

    def test_cancel_waits_for_dones_write(self):
        self.verified("a")
        out = {}
        with herd.lifecycle_lock(self.root):  # done holds the lock for its last check and its write
            t = threading.Thread(target=lambda: out.setdefault("rc", self.herd_cancel()))
            t.start()
            time.sleep(0.3)
            self.assertFalse((herd._dir(self.root, "a") / "cancelled").exists())
        t.join(10)
        self.assertTrue((herd._dir(self.root, "a") / "cancelled").is_file())

    def herd_cancel(self):
        herd.cancel_task(self.root, "a", "stop")
        return 0

    def test_overlapping_inits_leave_one_task(self):
        real = herd.herd_regression.baseline

        def slow(root, timeout=None):  # the baseline runs the whole suite: the window issue #431 found
            time.sleep(0.4)
            return real(root)
        results = {}

        def init(slug):
            try:
                herd.init_task(self.root, slug, "goal", quick_check="true")
                results[slug] = "ok"
            except ValueError as e:
                results[slug] = str(e)
        with mock.patch.object(herd.herd_regression, "baseline", slow):
            ts = [threading.Thread(target=init, args=(s,)) for s in ("a", "b")]
            for t in ts:
                t.start()
                time.sleep(0.1)
            for t in ts:
                t.join(10)
        self.assertEqual(sorted(results.values()).count("ok"), 1, results)
        self.assertIn("still active", [v for v in results.values() if v != "ok"][0])
        self.assertEqual(self.active(), next(s for s, v in results.items() if v == "ok"))

    def test_same_slug_twice_at_once(self):
        real = herd.herd_regression.baseline
        errors = []

        def slow(root, timeout=None):
            time.sleep(0.3)
            return real(root)

        def init():
            try:
                herd.init_task(self.root, "a", "goal", quick_check="true")
            except ValueError as e:
                errors.append(str(e))
        with mock.patch.object(herd.herd_regression, "baseline", slow):
            ts = [threading.Thread(target=init) for _ in range(2)]
            for t in ts:
                t.start()
            for t in ts:
                t.join(10)
        self.assertEqual(len(errors), 1)
        self.assertIn("already exists", errors[0])


if __name__ == "__main__":
    unittest.main()
