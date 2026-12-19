"""`herd supervise` limits (issue #385): attempts, one deadline over all of them, and a cost or token budget read
only from the agent's structured output. A run stopped by a limit is never complete. tests/supervise_agent.py is the
agent; no model is called."""
import json
import os
import subprocess
import time
import unittest

from scripts import herd, herd_supervise
from tests import test_supervise as S

PROMPTED = ["{prompt}"]


class Base(S.Base):
    def supervise(self, scenario, **kw):
        return herd_supervise.run(herd, self.root, S.agent(scenario) + PROMPTED, stdio=subprocess.DEVNULL, **kw)

    def record(self):
        return json.loads((herd._dir(self.root, "t1") / "supervise.json").read_text())

    def gone(self, pid):
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            time.sleep(0.02)
        return False


@unittest.skipUnless(hasattr(os, "killpg"), "process groups are POSIX")
class TestTime(Base):
    """The deadline stops the agent and its children: incomplete, reason time-limit, exit 4."""

    def test_time_limit(self):
        began = time.monotonic()
        r = self.supervise("hang", max_minutes=0.01, grace=0.3, attempts=3)
        self.assertLess(time.monotonic() - began, 2.5)
        self.assertEqual((r["verdict"], r["stop_reason"], len(r["attempts"])), ("incomplete", "time-limit", 1))
        self.assertEqual(herd_supervise.exit_code(r), 4)
        self.assertTrue(any("time-limit" in p for p in r["problems"]), r["problems"])
        leader, child = map(int, (self.root / "pids").read_text().split())
        self.assertTrue(self.gone(leader) and self.gone(child))

    def test_cli_exit_4(self):
        p = self.cli("--max-minutes", "0.01", "--grace", "0.3", "--json", "--", *S.agent("hang"))
        self.assertEqual(p.returncode, 4, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout.splitlines()[-1])["stop_reason"], "time-limit")


class TestAttempts(Base):
    """Attempts stop at N; the same problems twice stop early with no-progress."""

    def test_stops_at_n(self):
        r = self.supervise("vary", attempts=3)
        self.assertEqual((r["verdict"], r["stop_reason"], len(r["attempts"])), ("incomplete", "attempts", 3))
        self.assertEqual(herd_supervise.exit_code(r), 1)
        rec = self.record()
        self.assertEqual([a["attempt"] for a in rec["attempts"]], [1, 2, 3])
        for a in rec["attempts"]:
            for key in ("start", "end", "exit_code", "seconds", "cost_usd", "tokens", "problems", "stop_reason"):
                self.assertIn(key, a)
            self.assertTrue(a["problems"])

    def test_no_progress(self):
        r = self.supervise("failing", attempts=5)
        self.assertEqual((r["stop_reason"], len(r["attempts"])), ("no-progress", 2))
        self.assertEqual(r["attempts"][0]["problems"], r["attempts"][1]["problems"])
        self.assertEqual(herd_supervise.exit_code(r), 1)

    def test_default_is_one_attempt(self):
        r = self.supervise("failing")
        self.assertEqual((len(r["attempts"]), r["stop_reason"]), (1, "attempts"))

    def test_complete_stops(self):
        r = self.supervise("complete", attempts=3)
        self.assertEqual((r["verdict"], r["stop_reason"], len(r["attempts"])), ("complete", "complete", 1))
        self.assertEqual(self.record()["verdict"], "complete")

    def test_retries_need_the_placeholder(self):
        p = self.cli("--attempts", "2", "--", *S.agent("failing"))
        self.assertEqual(p.returncode, 2)
        self.assertIn("{prompt}", p.stderr)


class TestCost(Base):
    """A cost over the limit stops the run; no usage is unknown, never within budget."""

    def test_cost_limit(self):
        r = self.supervise("cost", attempts=3, max_cost=0.1)
        self.assertEqual((r["verdict"], r["stop_reason"], len(r["attempts"])), ("incomplete", "cost-limit", 1))
        self.assertEqual((r["cost_usd"], herd_supervise.exit_code(r)), (0.5, 4))

    def test_under_the_limit(self):
        r = self.supervise("cost", attempts=2, max_cost=5)
        self.assertEqual((r["stop_reason"], r["cost_usd"]), ("no-progress", 1.0))

    def test_unknown(self):
        r = self.supervise("failing", max_cost=0.1)
        self.assertIsNone(r["cost_usd"])
        self.assertIn("cost: unknown", r["cost_note"])
        self.assertIn("not enforced", r["cost_note"])
        p = self.cli("--max-cost", "0.1", "--", *S.agent("failing"))
        self.assertIn("cost: unknown", p.stdout)

    @unittest.skipUnless(hasattr(os, "killpg"), "process groups are POSIX")
    def test_token_limit_stops_mid_run(self):
        began = time.monotonic()
        r = self.supervise("tokens", max_tokens=100, grace=0.3)
        self.assertLess(time.monotonic() - began, 2.5)
        self.assertEqual((r["verdict"], r["stop_reason"], r["tokens"]), ("incomplete", "token-limit", 125))  # cached and reasoning are inside

    def test_both_limits_refused(self):
        p = self.cli("--max-cost", "1", "--max-tokens", "5", "--", *S.agent("failing"))
        self.assertEqual(p.returncode, 2)


class TestNeverComplete(Base):
    """No stop by a limit is complete, even when the evidence passes."""

    @unittest.skipUnless(hasattr(os, "killpg"), "process groups are POSIX")
    def test_time_limit_after_done(self):
        r = self.supervise("complete-hang", max_minutes=0.02, grace=0.2)
        self.assertEqual(herd.done_problems(self.root, "t1"), [])
        self.assertEqual((r["verdict"], r["stop_reason"]), ("incomplete", "time-limit"))
        self.assertEqual(herd_supervise.exit_code(r), 4)

    def test_cost_over_after_done(self):
        r = self.supervise("complete", max_cost=0.0)
        self.assertIsNone(r["cost_usd"])  # unknown cost is not a stop: the note says it was not enforced
        self.assertEqual(r["verdict"], "complete")


if __name__ == "__main__":
    unittest.main()
