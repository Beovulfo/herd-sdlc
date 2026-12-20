"""`herd supervise` (issue #382): run a coding agent, then decide from Herd's own state, not from anything the agent
wrote or said, whether its task is done. The agent is tests/supervise_agent.py; no model is called."""
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

from scripts import herd, herd_supervise
from tests import test_herd_cli as T
from tests.supervise_agent import CLAIM, TOML

AGENT = str(Path(__file__).resolve().parent / "supervise_agent.py")


def agent(scenario):
    return [sys.executable, AGENT, scenario]


class Base(T.Base):
    def setUp(self):
        super().setUp()
        T.git(self.root, "switch", "-q", "-c", "herd/t1")

    def supervise(self, scenario, task=None):
        return herd_supervise.run(herd, self.root, agent(scenario), task=task, stdio=subprocess.DEVNULL)

    def cli(self, *args):
        return T.run_herd(self.root, "supervise", *args)


class Incomplete(Base):
    """C1: an agent that exits 0 without valid evidence is reported incomplete (exit 1)."""

    def test_no_task(self):
        r = self.supervise("nothing")
        self.assertEqual((r["verdict"], r["exit_code"], r["task"]), ("incomplete", 0, None))
        self.assertIn("no Herd task was started or changed", r["problems"][0])

    def test_failing_check(self):
        r = self.supervise("failing")
        self.assertEqual((r["verdict"], r["exit_code"], r["task"]), ("incomplete", 0, "t1"))
        self.assertTrue(r["problems"])

    def test_hand_written_evidence(self):
        r = self.supervise("handmade")
        self.assertEqual(r["verdict"], "incomplete")
        self.assertTrue(r["problems"])

    def test_exit_code_1(self):
        p = self.cli("--", *agent("failing"))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("verdict: incomplete", p.stdout)

    def test_several_tasks_need_task(self):
        r = self.supervise("two")
        self.assertEqual((r["verdict"], r["task"]), ("incomplete", None))
        self.assertIn("--task", r["problems"][0])
        self.assertIn("t1", r["problems"][0])
        self.assertIn("t2", r["problems"][0])

    def test_task_option_picks_one(self):
        r = self.supervise("two", task="t2")
        self.assertEqual((r["verdict"], r["task"]), ("incomplete", "t2"))

    def test_unknown_task_option(self):
        r = self.supervise("nothing", task="nope")
        self.assertEqual(r["verdict"], "incomplete")
        self.assertIn("nope", r["problems"][0])


class Complete(Base):
    """C2: verified completion succeeds (exit 0), also when the task lives in a worktree."""

    def test_complete(self):
        r = self.supervise("complete")
        self.assertEqual((r["verdict"], r["exit_code"], r["task"], r["problems"]), ("complete", 0, "t1", []))

    def test_exit_code_0_and_json(self):
        p = self.cli("--json", "--", *agent("complete"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        r = json.loads(p.stdout)
        self.assertEqual((r["verdict"], r["task"]), ("complete", "t1"))
        for key in ("exit_code", "signal", "seconds", "task_root", "problems"):
            self.assertIn(key, r)

    def test_worktree(self):
        r = self.supervise("worktree")
        self.assertEqual((r["verdict"], r["task"]), ("complete", "wt"), r["problems"])
        self.assertNotEqual(Path(r["task_root"]).resolve(), self.root.resolve())

    def test_agent_failure_with_valid_evidence(self):
        r = self.supervise("complete-exit-1")
        self.assertEqual((r["verdict"], r["exit_code"]), ("complete", 1))

    def test_verified_without_done(self):
        r = self.supervise("verified-no-done")
        self.assertEqual(r["verdict"], "complete", r["problems"])
        self.assertIn("herd done", r["note"])


class Cancelled(Base):
    """C3: cancellation is respected (exit 3)."""

    def test_herd_cancel(self):
        r = self.supervise("cancel")
        self.assertEqual((r["verdict"], r["task"]), ("cancelled", "t1"))

    def test_herd_cancel_exit_code(self):
        p = self.cli("--", *agent("cancel"))
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)

    def _signal_stops_the_group(self, sig):
        cmd = [sys.executable, str(Path(herd.__file__)), "supervise", "--grace", "0.5", "--json", "--", *agent("hang")]
        sup = subprocess.Popen(cmd, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        pids = self.root / "pids"
        deadline = time.monotonic() + 2
        while not pids.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        leader, child = map(int, pids.read_text().split())
        sup.send_signal(sig)
        out, err = sup.communicate(timeout=2.5)
        self.assertEqual(sup.returncode, 3, out + err)
        self.assertEqual(json.loads(out)["verdict"], "cancelled")
        for pid in (leader, child):
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.02)
            else:
                self.fail(f"process {pid} of the agent's group is still running")

    @unittest.skipUnless(hasattr(os, "killpg"), "process groups are POSIX")
    def test_sigterm_kills_the_group(self):
        self._signal_stops_the_group(signal.SIGTERM)

    @unittest.skipUnless(hasattr(os, "killpg"), "process groups are POSIX")
    def test_sigint_kills_the_group(self):
        self._signal_stops_the_group(signal.SIGINT)


class SameRules(Base):
    """C4: done_problems() is what `herd done` refuses, and `herd done` behaves as before."""

    def setUp(self):
        super().setUp()
        self.task(TOML, attacks=True)

    def test_failing(self):
        T.run_herd(self.root, "verify")
        probs = herd.done_problems(self.root, "t1")
        self.assertTrue(probs)
        p = T.run_herd(self.root, "done")
        self.assertEqual(p.returncode, 1)
        self.assertIn("not done: " + "; ".join(probs), p.stderr)

    def test_uncommitted_with_pull_requests_on(self):
        (self.root / "greet.txt").write_text("hello")
        T.run_herd(self.root, "verify")
        (herd._dir(self.root, "t1") / "pr").write_text("https://example.com/pr/1\n")
        self.assertEqual(herd.problems(self.root, "t1"), [])
        probs = herd.done_problems(self.root, "t1")
        self.assertEqual(len(probs), 1)
        self.assertIn("commit the work first", probs[0])
        p = T.run_herd(self.root, "done")
        self.assertEqual(p.returncode, 1)
        self.assertIn("not done: " + probs[0], p.stderr)

    def test_passing(self):
        (self.root / "greet.txt").write_text("hello")
        T.run_herd(self.root, "verify")
        self.assertEqual(herd.done_problems(self.root, "t1"), [])
        before = sorted(p.name for p in herd._dir(self.root, "t1").iterdir())
        herd.done_problems(self.root, "t1")
        self.assertEqual(sorted(p.name for p in herd._dir(self.root, "t1").iterdir()), before)  # read-only
        self.assertEqual(T.run_herd(self.root, "done").returncode, 0)


class Guarded(Base):
    """C7: the guard denies an agent's writes to a task's evidence.md; `herd done` still writes it."""

    def test_denied(self):
        herd.init_task(self.root, "t1", "a task", request="a task")
        md = self.root / ".herd/tasks/t1/evidence.md"
        for tool in ("Edit", "Write"):
            out = herd.guard(self.root, {"cwd": str(self.root), "tool_name": tool, "tool_input": {"file_path": str(md)}})
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", tool)
        out = herd.guard(self.root, {"cwd": str(self.root), "tool_name": "Bash",
                                     "tool_input": {"command": "echo done > .herd/tasks/t1/evidence.md"}})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_herd_done_writes_it(self):
        self.supervise("complete")
        self.assertIn("evidence", (herd._dir(self.root, "t1") / "evidence.md").read_text().lower())


class NoClaims(Base):
    """C8: nothing the agent writes or says decides done."""

    def test_claims_do_not_count(self):
        r = self.supervise("handmade")
        self.assertIn(CLAIM, (herd._dir(self.root, "t1") / "evidence.md").read_text())
        self.assertFalse((self.root / ".herd/active").exists())
        self.assertEqual((r["exit_code"], r["verdict"]), (0, "incomplete"))
        self.assertEqual(r["problems"], herd.done_problems(self.root, "t1"))


class ChangedAfterDone(Base):
    """C9: an agent that passes `herd done` and then changes the tree (herd-pr187) is reported incomplete."""

    def test_stale(self):
        r = self.supervise("changed-after-done")
        self.assertEqual(r["verdict"], "incomplete")
        self.assertTrue(any("stale" in p for p in r["problems"]), r["problems"])


class Usage(Base):
    def test_no_command(self):
        self.assertEqual(self.cli().returncode, 2)
        self.assertEqual(self.cli("--json").returncode, 2)

    def test_command_not_found(self):
        p = self.cli("--", "no-such-agent-command-382")
        self.assertEqual(p.returncode, 2)
        self.assertIn("no-such-agent-command-382", p.stderr)


if __name__ == "__main__":
    unittest.main()
