"""The Stop hook (issue #383, measure first): it never blocks. With an active task it appends one line to the task's
stops.jsonl; with none it writes nothing. Run as the hooks run it, with Claude Code's and Codex's Stop input."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from scripts import herd
from tests import test_herd_cli as T

PLUGIN = Path(herd.__file__).resolve().parent.parent


def hook_command(name, event="Stop"):
    groups = json.loads((PLUGIN / "hooks" / name).read_text())["hooks"][event]
    return [h["command"] for g in groups for h in g["hooks"]][0]


class Base(T.Base):
    host = "claude"

    def event(self, **extra):
        ev = {"session_id": "s1", "transcript_path": str(self.root / "no-log.jsonl"), "cwd": str(self.root),
              "hook_event_name": "Stop", "stop_hook_active": False}
        if self.host == "codex":  # Codex adds the model and the turn's last message
            ev.update(model="gpt-5", turn_id="t-1", last_assistant_message="I am done.")
        return {**ev, **extra}

    def run_hook(self, event):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "CLAUDE_", "HERD_"))}
        env.update(CLAUDE_PLUGIN_ROOT=str(PLUGIN), PLUGIN_ROOT=str(PLUGIN))
        cmd = hook_command("codex.json" if self.host == "codex" else "hooks.json")
        p = subprocess.run(["sh", "-c", cmd], input=json.dumps(event), cwd=self.root, env=env, capture_output=True,
                           text=True, timeout=10)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))  # never a decision: the stop is allowed
        return p

    def lines(self):
        path = herd._dir(self.root, "t1") / "stops.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


class Claude(Base):
    def test_no_task_writes_nothing(self):
        self.run_hook(self.event())
        self.assertFalse((self.root / ".herd").exists())

    def test_early_stop_is_recorded(self):
        self.task()
        self.run_hook(self.event())
        rec, = self.lines()
        self.assertEqual((rec["task"], rec["session"], rec["host"], rec["done_tried"], rec["evidence"], rec["problems"]),
                         ("t1", "s1", self.host, False, "none", 1))

    def test_after_a_refused_done(self):
        self.task()
        T.run_herd(self.root, "verify")
        self.assertEqual(T.run_herd(self.root, "done").returncode, 1)
        self.run_hook(self.event(stop_hook_active=True))
        rec, = self.lines()
        self.assertEqual((rec["done_tried"], rec["evidence"], rec["problems"], rec["stop_hook_active"]),
                         (True, "fresh", 1, True))

    def test_after_done_writes_nothing(self):
        self.task(attacks=True)
        (self.root / "greet.txt").write_text("hello")
        T.run_herd(self.root, "verify")
        (self.root / ".herd/active").unlink()  # what `herd done` leaves
        self.run_hook(self.event())
        self.assertEqual(self.lines(), [])

    def test_each_stop_appends(self):
        self.task()
        self.run_hook(self.event())
        self.run_hook(self.event(session_id="s2"))
        self.assertEqual([r["session"] for r in self.lines()], ["s1", "s2"])

    def test_bad_input_still_allows(self):
        p = subprocess.run([sys.executable, herd.__file__, "stop-record"], input="not json", cwd=self.root,
                           capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_the_agent_cannot_write_the_record(self):
        self.task()
        path = str(herd._dir(self.root, "t1") / "stops.jsonl")
        out = herd.guard(self.root, {"cwd": str(self.root), "tool_name": "Write", "tool_input": {"file_path": path}})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")


class Codex(Claude):
    host = "codex"


if __name__ == "__main__":
    unittest.main()
