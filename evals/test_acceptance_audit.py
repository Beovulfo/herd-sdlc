import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from evals import acceptance_audit as audit
from evals.runs import Run


class Audit(unittest.TestCase):
    def test_patch_and_matching_local_outcome(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            work = root / "work"
            task = work / ".herd/tasks/problem"
            task.mkdir(parents=True)
            (work / "app.py").write_text("x = 0\n")
            before = audit.sources(work)
            (work / "app.py").write_text("x = 1\n")
            (work / "test_new.py").write_text("token = 'sensitive'\n")
            (root / "outside.py").write_text("private")
            (work / "link.py").symlink_to(root / "outside.py")
            (task / "evidence.md").write_text("done")
            (task / "evidence.json").write_text('{"results":[{"id":"C1","status":"passing","stdout":"private"}]}')
            (task / "task.toml").write_text('[[criteria]]\nid="C1"\ncheck="run"')
            (task / "regression.json").write_text('{"status":"recorded","tests":{"tests.test_one":"passed"}}')
            data = audit.capture(Run(root / "absent", work), before, [".::tests.test_one", ".::hidden"])
            self.assertEqual(data["tasks"]["problem"]["local_outcomes"],
                             {".::tests.test_one": "passed", ".::hidden": "absent"})
            self.assertIn("+x = 1", json.dumps(data))
            for forbidden in ("private", "sensitive", "link.py"):
                self.assertNotIn(forbidden, json.dumps(data))

    def test_distinguish_reviewer_from_failed_or_design_calls(self):
        run = Mock()
        run.tool_calls.return_value = [dict(name="Agent", input=dict(subagent_type="herd:herd-" + name),
                                            is_error=error) for name, error in
                                       [("designer", False), ("reviewer", True), ("reviewer", False)]]
        self.assertEqual(audit.review_calls(run), 1)

    def test_repeat_cannot_turn_a_miss_green(self):
        from unittest.mock import patch
        from evals import suite
        rec = {"instance": "demo", "herd_done": True, "passed": False, "failing": ["original"]}
        run = Mock()
        run.tool_calls.return_value = []
        with patch.object(audit, "capture", return_value={}), patch.object(
                suite, "verify", return_value={"passed": True, "failing": []}):
            suite.audit_result(rec, run, {}, "synthetic", "herd-history", 30)
        self.assertFalse(rec["passed"])
        self.assertEqual(rec["failing"], ["original"])
        self.assertTrue(rec["audit"]["repeat"]["passed"])
