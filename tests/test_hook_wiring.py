"""Every hook in plugin/hooks/hooks.json, run the way Claude Code runs it (issue #156): the exact `command` string
through `sh -c`, with CLAUDE_PLUGIN_ROOT set to plugin/ and a hook event as JSON on stdin, in a temporary project.
Other tests call the hook functions or build the argv themselves, so a broken quote or path in hooks.json passed CI."""
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_designer import SONNET, line
from tests.test_herd_cli import Base

PLUGIN = Path(herd.__file__).resolve().parent.parent
HOOKS = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]


def entries():
    """(event, matcher, hook) for every command hook in hooks.json."""
    return [(event, group.get("matcher"), hook) for event, groups in HOOKS.items() for group in groups
            for hook in group["hooks"]]


class TestHookWiring(Base):
    def setUp(self):
        super().setUp()
        logs = tempfile.TemporaryDirectory()  # outside the project, as Claude Code keeps them
        self.addCleanup(logs.cleanup)
        self.log = Path(logs.name) / "s1.jsonl"
        self.log.write_text("")

    def event(self, name, tool=None, **extra):
        ev = {"session_id": "s1", "transcript_path": str(self.log), "cwd": str(self.root), "hook_event_name": name}
        if tool:
            ev["tool_name"] = tool
        return {**ev, **extra}

    def cases(self):
        """One realistic event per hooks.json entry, keyed by (event, the herd.py subcommand)."""
        edit = {"file_path": str(self.root / "greet.py"), "old_string": "a", "new_string": "b"}
        return {
            ("Stop", "gate"): self.event("Stop", stop_hook_active=False),
            ("PostToolUse", "lint"): self.event("PostToolUse", "Edit", tool_input=edit, tool_response={}),
            ("PreToolUse", "preinit"): self.event("PreToolUse", "Bash",
                                                  tool_input={"command": "python3 scripts/herd.py status"}),
            ("PreToolUse", "guard"): self.event("PreToolUse", "Edit", tool_input=edit),
            ("SubagentStop", "design-hook"): self.event("SubagentStop", agent_type=herd.DESIGNER, agent_id="a1",
                                                        agent_transcript_path=str(self.subagent_log()),
                                                        stop_hook_active=False),
        }

    def subagent_log(self):
        """Where Claude Code keeps a subagent's log (spike S3), with one Sonnet line."""
        path = self.log.parent / self.log.stem / "subagents" / "agent-a1.jsonl"
        if not path.exists():
            path.parent.mkdir(parents=True)
            path.write_text(line(SONNET, isSidechain=True) + "\n")
        return path

    def run_hook(self, hook, event):
        """The hook's command as Claude Code runs it: a shell, the plugin root in the environment, the event on stdin."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "CLAUDE_"))}
        env.update(CLAUDE_PLUGIN_ROOT=str(PLUGIN), CLAUDE_PROJECT_DIR=str(self.root))
        return subprocess.run(["sh", "-c", hook["command"]], input=json.dumps(event), cwd=self.root, env=env,
                              capture_output=True, text=True, timeout=hook.get("timeout", 60))

    def key(self, event, hook):
        m = re.search(r'herd\.py"?\s+(\S+)', hook["command"])
        return event, m.group(1) if m else hook["command"]

    def output(self, p):
        """The hook's stdout: nothing, or one JSON object (what Claude Code parses)."""
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")
        return json.loads(p.stdout) if p.stdout.strip() else None

    def test_every_hook_has_a_case_and_its_matcher_matches_it(self):
        cases = self.cases()
        found = [self.key(event, hook) for event, _, hook in entries()]
        self.assertEqual(sorted(found), sorted(cases), "a hook in hooks.json without a case here, or the reverse")
        for event, matcher, hook in entries():
            ev = cases[self.key(event, hook)]
            subject = ev.get("tool_name") or ev.get("agent_type")
            if matcher is not None:
                self.assertTrue(re.fullmatch(matcher, subject), (matcher, subject))

    def test_with_no_task_every_hook_exits_0_and_prints_nothing(self):
        cases = self.cases()
        for event, _, hook in entries():
            with self.subTest(hook=hook["command"]):
                self.assertIsNone(self.output(self.run_hook(hook, cases.get(self.key(event, hook), self.event(event)))))

    def test_with_an_active_task_every_hook_exits_0_and_prints_nothing_or_json(self):
        self.task()
        cases = self.cases()
        for event, _, hook in entries():
            with self.subTest(hook=hook["command"]):
                out = self.output(self.run_hook(hook, cases.get(self.key(event, hook), self.event(event))))
                self.assertTrue(out is None or isinstance(out, dict), out)

    def hook(self, event, name):
        return next(h for e, _, h in entries() if self.key(e, h) == (event, name))

    def test_the_stop_hook_blocks_a_task_without_evidence(self):
        self.task()
        out = self.output(self.run_hook(self.hook("Stop", "gate"), self.cases()["Stop", "gate"]))
        self.assertEqual(out["decision"], "block")
        self.assertIn("t1", out["reason"])

    def test_the_guard_denies_an_edit_to_herd_state(self):
        self.task()
        state = str(self.root / ".herd/tasks/t1/evidence.json")  # Herd state; task.toml is the agent's to edit
        ev = self.event("PreToolUse", "Edit", tool_input={"file_path": state, "old_string": "a", "new_string": "b"})
        out = self.output(self.run_hook(self.hook("PreToolUse", "guard"), ev))
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_the_design_hook_records_the_designer_model(self):
        self.task()
        self.assertIsNone(self.output(self.run_hook(self.hook("SubagentStop", "design-hook"),
                                                    self.cases()["SubagentStop", "design-hook"])))
        self.assertEqual(json.loads((self.root / ".herd/tasks/t1/design.json").read_text())["model"], SONNET)


if __name__ == "__main__":
    unittest.main()
