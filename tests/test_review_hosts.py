"""Real hook commands, simulated Codex events, shared verification rules."""
import json
import os
import subprocess
import tomllib
from pathlib import Path
from unittest.mock import patch

from scripts import herd
from tests.test_designer import Repo, TASK

PLUGIN = Path(herd.__file__).resolve().parents[1]


class Hosts(Repo):
    def invoke(self, event, **fields):
        groups = json.loads((PLUGIN / "hooks/codex.json").read_text())["hooks"][event]
        data = dict(cwd=str(self.root), session_id="parent", hook_event_name=event, agent_type="herd-reviewer",
                    agent_id="child", turn_id="turn-1", model="review-model", transcript_path=None)
        data.update(fields)
        result = subprocess.run(["sh", "-c", groups[0]["hooks"][0]["command"]], cwd=self.root,
                                env=dict(os.environ, PLUGIN_ROOT=str(PLUGIN)), input=json.dumps(data),
                                capture_output=True, text=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        if event == "SubagentStop":
            self.assertEqual(json.loads(result.stdout), {})

    def codex(self, config=None):
        with patch.dict(os.environ, HERD_HOST="codex", CODEX_THREAD_ID="parent"):
            self.init(toml=config)
        self.path = self.dir / "review.json"

    def test_codex_matches_session_and_child_without_claude_log(self):
        self.codex('[models]\nreview="review-model"\nbuild="small-model"\n')
        self.invoke("SubagentStart", session_id="other")
        self.invoke("SubagentStart", agent_type="explorer")
        self.assertFalse(self.path.exists())
        self.invoke("SubagentStart")
        msg = "REVIEW GAP C1 empty name should greet"
        self.invoke("SubagentStop", agent_id="other", last_assistant_message=msg)
        self.invoke("SubagentStop", session_id="other", last_assistant_message=msg)
        self.assertNotIn("verdict", json.loads(self.path.read_text()))
        self.invoke("SubagentStop", last_assistant_message=msg)
        record = json.loads(self.path.read_text())
        self.assertEqual((record["host"], record["model"]), ("codex", "review-model"))
        self.assertEqual(herd.herd_review.status(record, herd.load_task(self.root, "t1")), "completed")
        self.assertTrue(herd.herd_review.problems(herd, self.root, "t1", dict(results=[])))
        self.invoke("SubagentStop", last_assistant_message="REVIEW CLEAR later")
        self.assertEqual(json.loads(self.path.read_text()), record)

    def test_codex_preinit_ownership_and_missing_output(self):
        with patch.dict(os.environ, HERD_HOST="codex", CODEX_THREAD_ID=""):
            herd.preinit(dict(cwd=str(self.root), session_id="parent",
                              tool_input={"command": 'python3 scripts/herd.py init t1 "Add a greeting"'}))
            self.init()
        self.invoke("SubagentStart")
        self.invoke("SubagentStop", last_assistant_message=None)
        record = json.loads((self.dir / "review.json").read_text())
        self.assertEqual(herd.herd_review.status(record, herd.load_task(self.root, "t1")), "unverified")

    def test_host_isolation_and_review_setting(self):
        self.session("local-model")
        self.init(toml='[models]\nreview="local-review"\nbuild="local-small"\n')
        self.invoke("SubagentStart")
        self.assertFalse((self.dir / "review.json").exists())
        self.assertEqual(herd.task_models(self.root, "t1")["review"], "local-review")
        self.assertIn("local-review", " ".join(herd.routing(self.root, "t1")))
        self.assertEqual(herd.herd_review.snapshot(tomllib.loads(TASK)),
                         herd.herd_review.snapshot(herd.load_task(self.root, "t1")))

    def test_codex_mismatch_keeps_binding_and_never_waives_findings(self):
        self.codex('[models]\nreview="different-model"\n')
        self.invoke("SubagentStart")
        self.invoke("SubagentStop", last_assistant_message="REVIEW GAP C1 empty name")
        review = herd.herd_review
        self.assertIn("differs", review.summary(herd, self.root, "t1"))
        row = dict(id="C1", check="test -f greet.txt")
        linked = dict(id="R1", check="python3 -m unittest test_empty", status="passing", source="agent-proposed")
        (self.dir / "task.toml").write_text(TASK + '''
[[criteria]]
id = "R1"
source = "agent-proposed"
text = "empty name"
review_of = "C1"
check = "python3 -m unittest test_empty"
''')
        self.assertFalse(review.problems(herd, self.root, "t1", dict(results=[row, linked])))
        self.assertTrue(review.problems(herd, self.root, "t1", dict(results=[row, dict(linked, zero_tests=True)])))
        self.assertTrue(review.problems(herd, self.root, "t1", dict(results=[row])))

    def test_codex_profile_and_missing_model(self):
        profile = tomllib.loads((PLUGIN.parent / "examples/codex/herd-reviewer.toml").read_text())
        self.assertEqual(profile["name"], "herd-reviewer")
        self.assertIn("REVIEW GAP", profile["developer_instructions"])
        self.codex()
        self.invoke("SubagentStart")
        self.invoke("SubagentStop", model=None, last_assistant_message="REVIEW CLEAR empty name tested")
        self.assertEqual(json.loads(self.path.read_text())["reason"], "missing-model")
