"""Codex hook payloads and the persisted single-session workflow."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import committed_repo


class TestCodexPlugin(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        committed_repo(self.root)
        self.log = self.root / ".git" / "session.jsonl"

    def run_herd(self, *args, hook=None, codex=True):
        env = dict(os.environ)
        env.pop("HERD_HOST", None)
        if codex:
            env["HERD_HOST"] = "codex"
        return subprocess.run([sys.executable, herd.__file__, *args], cwd=self.root, env=env,
                              input=json.dumps(hook) if hook else "", capture_output=True, text=True, check=True)

    def test_codex_init_remembers_workflow_and_early_patch(self):
        patch = "*** Begin Patch\n*** Add File: app.py\n+print(1)\n*** End Patch"
        self.log.write_text(json.dumps({"type": "response_item", "payload": {
            "type": "custom_tool_call", "name": "apply_patch", "input": patch}}) + "\n")
        (self.root / "app.py").write_text("print(1)\n")
        self.run_herd("preinit", hook={
            "cwd": str(self.root), "tool_name": "Bash", "transcript_path": str(self.log),
            "tool_input": {"command": f'python3 "{herd.__file__}" init demo "Build a demo"'},
        })
        self.run_herd("init", "demo", "Build a demo", "--standard", "--request", "Build a demo exactly.")
        task = self.root / ".herd/tasks/demo"
        start = json.loads((task / "start.json").read_text())
        self.assertIn("app.py", start["agent_edits"])
        self.assertEqual((task / "request.md").read_text(), "Build a demo exactly.")
        self.assertIn("Build: here, in the Codex session", self.run_herd("status", codex=False).stdout)
        self.assertIn("ANSWERS.md is missing", "\n".join(herd.design_problems(self.root, "demo")))
        (task / "ANSWERS.md").write_text("Design answers.\n")
        self.assertEqual(herd.design_problems(self.root, "demo"), [])
        self.assertIn("model attribution unavailable", herd.design_line(self.root, "demo"))

    def test_patch_guard_checks_move_destination(self):
        self.run_herd("init", "demo", "Build a demo")
        patch = "*** Begin Patch\n*** Update File: app.py\n*** Move to: .env\n*** End Patch"
        hook = {"cwd": str(self.root), "tool_name": "apply_patch", "tool_input": {"command": patch}}
        result = json.loads(self.run_herd("guard", hook=hook).stdout)["hookSpecificOutput"]
        self.assertEqual(result["permissionDecision"], "deny")
        self.assertIn(".env", result["permissionDecisionReason"])
        hook["tool_input"]["command"] = patch.replace(".env", "new.py")
        self.assertEqual(self.run_herd("guard", hook=hook).stdout, "")
