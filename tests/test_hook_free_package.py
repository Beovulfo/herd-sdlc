"""Installable artifacts share the standard workflow without loading hooks."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts import herd
from scripts.package_hook_free import build
from tests.test_herd_cli import committed_repo

REQUEST = "Change the app text to new."
TASK = f'''goal = "{REQUEST}"
test_budget = "One exact-line check"
known_limits = "Only app.txt is checked"
inputs = []

[[criteria]]
id = "C1"
text = "{REQUEST}"
source = "human"
coverage = "Checks the exact resulting text"
check = "grep -qx new app.txt"
'''
ATTACK_NOTES = {
    "bad-input": "This static text has no input.",
    "collision": "There are no input identifiers.",
    "one-bad-part": "There is no input collection.",
    "recount": "The text file produces no computed quantities.",
    "refusal": "The text file has no input to refuse.",
    "other-reading": "The request specifies one exact replacement string.",
}


class TestHookFreePackage(unittest.TestCase):
    def test_artifacts_match_except_for_host_manifests(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = {}
            for host in ("codex", "claude"):
                manifest_path = f".{host}-plugin/plugin.json"
                with ZipFile(build(Path(tmp), host)) as archive:
                    contents = {name: archive.read(name) for name in archive.namelist()}
                    manifest = json.loads(contents.pop(manifest_path))
                self.assertNotIn("hooks", manifest)
                self.assertFalse(any(name.startswith(("hooks/", "agents/")) for name in contents))
                self.assertIn("scripts/hook-free", contents)
                packages[host] = contents
            self.assertEqual(packages["codex"], packages["claude"])

    def test_standard_workflow_in_codex(self):
        self.standard_workflow("codex")

    def test_standard_workflow_in_claude_code(self):
        self.standard_workflow("claude")

    def standard_workflow(self, host):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp)
            project = dist / "project"
            project.mkdir()
            committed_repo(project)
            with ZipFile(build(dist, host)) as archive:
                archive.extractall(dist / "plugin")
            cli = dist / "plugin/scripts/herd.py"
            env = dict(os.environ)
            env.pop("HERD_HOST", None)
            if host == "codex":
                env["HERD_HOST"] = "codex"

            def call(*args, expected=0, argv=(sys.executable, cli)):
                result = subprocess.run([*argv, *args], env=env, cwd=project, capture_output=True, text=True)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                return result.stdout + result.stderr

            call("init", "smoke", REQUEST, "--standard", "--request", REQUEST)
            task = project / ".herd/tasks/smoke"
            start = json.loads((task / "start.json").read_text())
            self.assertTrue(start["hook_free"])
            status = call("status")
            if host == "codex":
                self.assertNotIn("Sonnet", status)
                self.assertNotEqual(start["models"], {"design": "sonnet", "build": "sonnet"})
            else:
                self.assertEqual(start["models"], {"design": "sonnet", "build": "sonnet"})
                self.assertIn("Design: here, in this session, which must run on Sonnet", status)
                self.assertIn("Build: here, in this session, which must run on Sonnet", status)
            self.assertNotIn("session", start)
            self.assertEqual((task / "request.md").read_text(), REQUEST)
            # Reopen through the full CLI to exercise persisted mode, even outside the package.
            full = (sys.executable, herd.__file__)
            self.assertIn("Build: here", call("status", argv=full))
            self.assertNotIn("session's log", call("reopen", "smoke", argv=full))
            (task / "task.toml").write_text(TASK)
            for attack, reason in ATTACK_NOTES.items():
                call("note", "--tried", "--attack", attack, f"n/a: {reason}")
            self.assertIn("failing, as expected", call("verify", "--red"))
            (project / "app.txt").write_text("new\n")
            call("verify")
            subprocess.run(["git", "add", "app.txt"], cwd=project, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "Update app text"], cwd=project, check=True, capture_output=True)
            self.assertIn("ANSWERS.md is missing", call("done", expected=1))
            (task / "ANSWERS.md").write_text("The output is the exact line new.\n")
            self.assertIn("evidence is fresh and passing", call("done"))
