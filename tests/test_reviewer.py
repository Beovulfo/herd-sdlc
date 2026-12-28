"""Review evidence binds a stop to its launch, session, criteria and distinct passing checks."""
import json

from scripts import herd
from tests.test_designer import Repo, SONNET, TASK

REVIEW = "herd:herd-reviewer"


class Reviewer(Repo):
    def setUp(self):
        super().setUp()
        self.session(SONNET)
        self.init()
        self.path = self.dir / "review.json"

    def start(self, agent="a1", log=None):
        herd.design_hook(self.root, dict(agent_type=REVIEW, agent_id=agent, transcript_path=str(log or self.main),
                                         hook_event_name="SubagentStart"))

    def finish(self, cid="C1", agent="a1", **extra):
        gaps = [{"criterion": cid, "gap": "empty name must still greet"}] if cid else []
        message = dict(model=SONNET, content=json.dumps(dict(summary="tested boundary", findings=gaps)))
        raw = json.dumps(dict(type="assistant", message=message, isSidechain=True))
        proc = self.stop(agent=REVIEW, raw=raw, hook_event_name="SubagentStop", agent_id=agent, **extra)
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def status(self):
        return herd.herd_review.status(herd._state(self.path, None), herd.load_task(self.root, "t1"))

    def test_line_verdicts_require_explicit_unambiguous_decisions(self):
        review = herd.herd_review
        original = {"C1": "hash"}
        for raw in ("REVIEW CLEAR negative numbers rejected by test_sign",
                    "REVIEW GAP C1 negative value accepted, test -1\nREVIEW GAP C1 missing zero, test 0"):
            self.assertTrue(review.valid(review.parse_verdict(raw), original))
        for raw in ("Looks good", "REVIEW CLEAR", "REVIEW GAP C2 unknown",
                    "REVIEW CLEAR all covered\nREVIEW GAP C1 missed case", "REVIEW GAP C1 missing\nREVIEW GAP C2"):
            self.assertFalse(review.valid(review.parse_verdict(raw), original))

    def test_red_prompt_waits_for_current_verdict(self):
        from unittest.mock import patch
        with patch("builtins.print") as output:
            herd.herd_review.prompt(herd, self.root, "t1")
            self.assertIn("herd:herd-reviewer", output.call_args.args[0])
            self.start()
            herd.herd_review.prompt(herd, self.root, "t1")
            self.assertIn("Wait", output.call_args.args[0])
            self.finish(cid=None)
            output.reset_mock()
            herd.herd_review.prompt(herd, self.root, "t1")
            output.assert_not_called()

    def test_only_matching_agent_log_and_session_count(self):
        self.start(log=self.logs / "alien.jsonl")
        self.finish()
        self.assertEqual(self.status(), "missing")
        self.start()
        self.finish(agent="a2")
        self.finish(agent_transcript_path=str(self.main))
        self.assertEqual(self.status(), "pending")
        self.finish(cid="unknown")
        self.assertEqual(self.status(), "unverified")
        self.start()
        self.finish(cid=None)
        self.assertEqual(self.status(), "completed")
        (self.dir / "task.toml").write_text(TASK.replace("it greets", "changed"))
        self.assertEqual(self.status(), "stale")

    def test_changed_during_review_cannot_be_credited(self):
        self.start()
        (self.dir / "task.toml").write_text(TASK.replace("greet.txt", "other.txt"))
        self.finish()
        self.assertEqual(self.status(), "stale")
        record = json.loads(self.path.read_text())
        data = herd.herd_review.details(record, herd.load_task(self.root, "t1"))
        self.assertTrue(data["completed"] and data["changed_at_stop"])
        self.assertEqual(data["findings"], ["C1"])
        self.assertTrue(herd.herd_review.problems(herd, self.root, "t1", {"results": []}))

    def test_finding_needs_distinct_linked_passing_evidence(self):
        self.start()
        self.finish()
        self.start(agent="a2")
        self.finish(cid=None, agent="a2")
        self.assertEqual(self.status(), "completed")
        review = herd.herd_review
        original = dict(id="C1", check="test -f greet.txt", status="passing")
        new = dict(id="R1", source="agent-proposed", check="python3 -m unittest test_empty", status="passing")

        def issues(*rows):
            return review.problems(herd, self.root, "t1", dict(results=[original, *rows]))

        self.assertIn("R1 on C1", issues()[0])
        self.assertTrue(issues(new))
        (self.dir / "task.toml").write_text(TASK + '''
[[criteria]]
id = "R1"
source = "agent-proposed"
text = "empty name"
review_of = "C1"
check = "python3 -m unittest test_empty"
''')
        self.assertEqual(self.status(), "completed")
        for change in [dict(status="failing"), dict(zero_tests=True), dict(check=original["check"]), dict(check=""), dict(check="true")]:
            self.assertTrue(issues(dict(new, **change)))
        self.assertEqual(issues(new), [])
        self.assertIn("R1 for C1", review.summary(herd, self.root, "t1"))
