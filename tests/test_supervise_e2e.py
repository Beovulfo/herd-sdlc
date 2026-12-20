"""The supervise loop end to end (issues #384, #385, #386): attempts, the resume brief and hidden acceptance tests
together. tests/supervise_agent.py is the agent; no model is called."""
import json
import subprocess
import unittest

from scripts import herd, herd_supervise
from tests import test_supervise as S
from tests.test_supervise_acceptance import CMD, Base as AcceptBase


class Learns(AcceptBase):
    """Wrong on attempt 1 (`herd done` passes, acceptance fails); attempt 2 gets the brief with the failing test's
    name, reopens the task and finishes right."""

    def test_wrong_then_right(self):
        r = self.supervise("learns", attempts=3, prompt="build the greeting")
        self.assertEqual((r["verdict"], r["stop_reason"], len(r["attempts"])), ("complete", "complete", 2),
                         r["problems"])
        first, second = r["attempts"]
        self.assertEqual(first["problems"], ["hidden acceptance tests failed: test_greeting"])
        self.assertEqual((first["acceptance"]["passed"], second["acceptance"]["passed"]), (False, True))
        brief = (self.root / "prompt-2").read_text()
        self.assertIn("Resume Herd task t1", brief)
        self.assertIn("test_greeting", brief)
        self.assertIn("`herd reopen t1`", brief)
        self.assertNotIn("assertEqual", brief)  # names only
        rec = json.loads((herd._dir(self.root, "t1") / "supervise.json").read_text())
        self.assertEqual([a["attempt"] for a in rec["attempts"]], [1, 2])
        self.assertEqual(herd_supervise.exit_code(r), 0)


class NeverProgresses(S.Base):
    def test_no_progress(self):
        r = herd_supervise.run(herd, self.root, S.agent("failing") + ["{prompt}"], attempts=4,
                               stdio=subprocess.DEVNULL)
        self.assertEqual((r["verdict"], r["stop_reason"], len(r["attempts"])), ("incomplete", "no-progress", 2))

    def test_cli(self):
        p = self.cli("--attempts", "4", "--acceptance-cmd", CMD, "--", *S.agent("failing"), "{prompt}")
        self.assertEqual(p.returncode, 2)  # --acceptance-cmd alone is refused before any attempt
        p = self.cli("--attempts", "4", "--", *S.agent("failing"), "{prompt}")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("stop reason: no-progress", p.stdout)


if __name__ == "__main__":
    unittest.main()
