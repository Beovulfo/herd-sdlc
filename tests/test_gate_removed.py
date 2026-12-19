"""Issue #297: the Stop gate is removed (issue #383 adds a Stop hook that only records, tests/test_stop_hook.py). Its hook and `herd gate` are gone; `herd done` and `herd cancel` still work."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd
from tests.test_herd_cli import committed_repo, run_herd

HOOKS = Path(herd.__file__).resolve().parents[1] / "hooks" / "hooks.json"


class HooksFile(unittest.TestCase):
    def test_hooks_json_parses_and_its_stop_event_only_records(self):
        hooks = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]
        stop = [h["command"] for group in hooks["Stop"] for h in group["hooks"]]  # issue #383: measure, never block
        self.assertEqual([c.rsplit(" ", 1)[-1] for c in stop], ["stop-record"])
        self.assertIn("SubagentStop", hooks)  # the design hook stays
        self.assertNotIn('herd.py" gate', HOOKS.read_text(encoding="utf-8"))


class GateCommand(unittest.TestCase):
    def test_herd_gate_is_an_unknown_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            committed_repo(Path(tmp))
            p = subprocess.run([sys.executable, herd.__file__, "gate"], cwd=tmp, input="{}",
                               capture_output=True, text=True)
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertIn("unknown command", p.stderr)
        self.assertNotIn("Traceback", p.stderr)


class DoneAndCancel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        committed_repo(self.root)

    def init(self, slug, check):
        r = run_herd(self.root, "init", slug, "Add a greeting", "--quick", check)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_done_refuses_with_no_evidence(self):
        self.init("t1", "test -f greet.txt")
        r = run_herd(self.root, "done", "t1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("not done", r.stderr)
        self.assertIn("no evidence yet", r.stderr)

    def test_done_refuses_a_failing_criterion(self):
        self.init("t2", "false")
        self.assertEqual(run_herd(self.root, "verify", "t2").returncode, 1)
        r = run_herd(self.root, "done", "t2")
        self.assertEqual(r.returncode, 1)
        self.assertIn("C1 is failing", r.stderr)

    def test_cancel_writes_stopped_json_with_reason_cancelled(self):
        self.init("t3", "test -f greet.txt")
        r = run_herd(self.root, "cancel", "t3", "--reason", "no longer needed")
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads((self.root / ".herd" / "tasks" / "t3" / "stopped.json").read_text())
        self.assertEqual(rec["reason"], "cancelled")
        self.assertEqual(rec["detail"], "no longer needed")
        self.assertIs(rec["resumable"], False)
        self.assertEqual(rec["next"], "start a new task")
        self.assertEqual(set(rec), {"at", "reason", "detail", "problems", "evidence", "elapsed_s", "resumable", "next"})

    def test_cancel_succeeds_when_the_record_cannot_be_written(self):
        self.init("t4", "test -f greet.txt")
        with mock.patch.object(herd, "write_stop", side_effect=OSError("disk full")):
            r = run_herd(self.root, "cancel", "t4")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIsNotNone(herd.cancelled(self.root, "t4"))


if __name__ == "__main__":
    unittest.main()
