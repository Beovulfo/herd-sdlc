"""The live smoke driver's assertions; these tests exercise no model and make no live-run claim."""
import json
import runpy
import tempfile
import unittest
from pathlib import Path

DRIVER = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/verify_codex_supervise.py"))
TURN = {"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 10}}


class Assertions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.state = self.repo / ".herd/tasks/check"
        self.state.mkdir(parents=True)

    def evaluate(self, case, report, code, events=None, prompts=(), brief="", before=0):
        return DRIVER["evaluate"](case, self.repo, self.state, report, code,
                                  [TURN] if events is None else events, prompts, brief, before)[0]

    def save(self, name, data):
        (self.state / name).write_text(json.dumps(data) + "\n")

    def test_missing_turn_is_blocked(self):
        for case in DRIVER["CASES"]:
            self.assertEqual(self.evaluate(case, {}, 1, events=[]), "BLOCKED")

    def test_stop_needs_a_new_native_record(self):
        report = {"verdict": "incomplete", "attempts": [{"exit_code": 0}]}
        self.assertEqual(self.evaluate("stop", report, 1), "FAIL")
        self.save("stops.jsonl", {"host": "codex", "task": "stop", "problems": 1})
        self.assertEqual(self.evaluate("stop", report, 1), "PASS")
        self.assertEqual(self.evaluate("stop", report, 1, before=1), "FAIL")

    def test_token_count_and_supervisor_exit(self):
        report = {"verdict": "incomplete", "stop_reason": "token-limit", "tokens": 110, "attempts": [{}]}
        self.assertEqual(self.evaluate("token", report, 4), "PASS")
        self.assertEqual(self.evaluate("token", report, 1), "FAIL")
        self.assertEqual(self.evaluate("token", {**report, "tokens": 100}, 4), "FAIL")

    def test_retry_needs_real_done_refusal_and_exact_brief(self):
        report = {"verdict": "complete", "attempts": [{"problems": ["C1 failing"], "exit_code": 0},
                                                     {"problems": [], "exit_code": 0}]}
        (self.repo / "greet.txt").touch()
        (self.state / "evidence.md").touch()
        opts = {"events": [TURN, TURN], "prompts": [["first"], ["resume"]], "brief": "resume"}
        self.assertEqual(self.evaluate("retry", report, 0, **opts), "FAIL")
        (self.state / "done-refused").touch()
        self.assertEqual(self.evaluate("retry", report, 0, **opts), "PASS")
        self.assertEqual(self.evaluate("retry", report, 0, **{**opts, "brief": "different"}), "FAIL")

    def test_acceptance_needs_done_and_external_failure(self):
        report = {"verdict": "incomplete", "attempts": [{"exit_code": 0}]}
        self.save("acceptance.json", {"passed": False, "failing": ["test_greeting"]})
        self.assertEqual(self.evaluate("acceptance", report, 1), "FAIL")
        (self.state / "evidence.md").touch()
        self.assertEqual(self.evaluate("acceptance", report, 1), "PASS")
        (self.repo / "test_accept.py").touch()
        self.assertEqual(self.evaluate("acceptance", report, 1), "FAIL")


if __name__ == "__main__":
    unittest.main()
