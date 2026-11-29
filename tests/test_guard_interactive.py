"""Issue #213: an interactive terminal omits `run_in_background` and runs the spawn in the background. The guard allows
the omitted value outside headless sessions, and the Stop gate waits while a Herd subagent runs."""
import json
import os
import random
import re
from pathlib import Path
from unittest import mock

from scripts import herd
from tests.test_gate_mutants import EDIT, GateCase
from tests.test_herd_guard import Base

ROOT = Path(__file__).resolve().parent.parent
SPIKE = ROOT / "docs/spikes/s7-interactive-spawn.md"
HERD = ("herd:herd-designer", "herd:herd-builder")
KEY = "CLAUDE_CODE_ENTRYPOINT"
ENTRYPOINTS = (None, "cli", "sdk-cli", "", "claude-vscode", "sdk-cli-x", "SDK-CLI")
ABSENT = object()
VALUES = (ABSENT, False, True, None, 0, 1, "false", "False", "", [], {})
JUNK = (None, 3, "running", [], {}, {"type": "subagent"}, {"agent_type": HERD[0]},
        {"type": "subagent", "status": "running", "agent_type": [HERD[0]]},
        {"type": "subagent", "status": "completed", "agent_type": HERD[0]},
        {"type": "shell", "status": "running", "agent_type": HERD[0]},
        {"type": "subagent", "status": "running", "agent_type": "general-purpose"},
        {"type": "subagent", "status": "running", "agent_type": ""})


def running(kind=HERD[0], **change):
    return {"id": "a1", "type": "subagent", "status": "running", "description": "d", "agent_type": kind, **change}


def spawn_input(kind, value=ABSENT):
    inp = {"description": "d", "prompt": "p", "subagent_type": kind}
    if value is not ABSENT:
        inp["run_in_background"] = value
    return inp


def entrypoint(value):
    env = {k: v for k, v in os.environ.items() if k != KEY}
    if value is not None:
        env[KEY] = value
    return mock.patch.dict(os.environ, env, clear=True)


def snapshot(folder):
    return {str(p): p.read_bytes() for p in sorted(Path(folder).rglob("*")) if p.is_file()}


class GuardCalls(Base):
    def spawn(self, kind, value=ABSENT, entry=None):
        with entrypoint(entry):
            return herd.guard(self.root, {"cwd": str(self.root), "tool_name": "Agent",
                                          "tool_input": spawn_input(kind, value)})

    def guard_notes(self):
        return [n["text"] for n in herd.load_notes(self.root, "t1") if n.get("kind") == "guard"]

    def stop(self, tasks=ABSENT):
        return herd.gate(self.root, {} if tasks is ABSENT else {"background_tasks": tasks})


class TestGuard(GuardCalls):
    def test_omitted_value_is_allowed_outside_headless(self):
        for kind in HERD:
            for entry in (None, "cli"):
                self.assertIsNone(self.spawn(kind, entry=entry), (kind, entry))
        self.assertEqual(self.guard_notes(), [])

    def test_omitted_value_is_denied_headless_and_true_everywhere(self):
        for kind in HERD:
            self.assertDenied(self.spawn(kind, entry="sdk-cli"))
            for entry in ENTRYPOINTS:
                self.assertDenied(self.spawn(kind, True, entry), entry)
        self.assertIsNone(self.spawn(HERD[0]))


class TestGate(GuardCalls):
    def test_stop_is_allowed_while_a_herd_agent_runs_and_nothing_is_written(self):
        before = snapshot(self.root / ".herd")
        for _ in range(herd.MAX_BLOCKS + 2):
            for kind in HERD:
                self.assertIsNone(self.stop([running(kind)]), kind)
        self.assertEqual(snapshot(self.root / ".herd"), before)

    def test_stop_blocks_again_once_the_agent_has_finished(self):
        self.assertIsNone(self.stop([running()]))
        for tasks in ([], ABSENT):
            self.assertIn("1/" if tasks == [] else "2/", self.stop(tasks)["reason"])


class TestGateNoTask(GateCase):
    def test_no_task_stop_waits_for_a_running_herd_agent(self):
        log = self.run_log(EDIT)
        before = snapshot(self.root)
        for kind in HERD:
            self.assertIsNone(herd.gate(self.root, {"transcript_path": str(log), "background_tasks": [running(kind)]}))
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(herd.gate(self.root, {"transcript_path": str(log), "background_tasks": []})["decision"], "block")


class TestBadInput(GuardCalls):
    def test_malformed_background_tasks_change_nothing_and_a_good_entry_among_them_counts(self):
        for tasks in (None, 0, True, "herd:herd-designer", running(), {"a": 1}, [], list(JUNK), *[[j] for j in JUNK]):
            (self.root / ".herd/tasks/t1/gate_blocks").unlink(missing_ok=True)
            self.assertEqual(self.stop(tasks)["decision"], "block", tasks)
        self.assertIsNone(self.stop([*JUNK, running()]))

    def test_cli_never_shows_a_traceback(self):
        for raw in ("", "not json", "[1]", '{"tool_name": "Agent", "tool_input": 3}'):
            run = self.cli(raw)
            self.assertEqual(run.returncode, 0, raw)
            self.assertNotIn("Traceback", run.stderr)
        self.assertIsNone(self.spawn(HERD[0]))


class TestCollision(GuardCalls):
    def test_entries_sharing_an_id_or_type_any_running_herd_one_counts(self):
        done = running(status="completed")
        other = running("general-purpose")
        for tasks in ([done, running()], [running(), done], [other, running()], [running(), running()],
                      [running(HERD[1]), other, done]):
            self.assertIsNone(self.stop(tasks), tasks)
        self.assertEqual(self.stop([done, done, other])["decision"], "block")


class TestRecount(GuardCalls):
    def test_guard_notes_count_exactly_the_denied_spawns(self):
        rng, denied = random.Random(213), 0
        for _ in range(60):
            value, entry = rng.choice((ABSENT, ABSENT, True)), rng.choice((None, "cli", "sdk-cli"))
            kind = rng.choice(HERD)
            denied += value is True or entry == "sdk-cli"
            self.spawn(kind, value, entry)
        notes = self.guard_notes()
        self.assertEqual(sum("recovered" not in n for n in notes), denied)


class TestRefusal(GuardCalls):
    def test_seeded_spawns_match_a_plain_rule(self):
        rng = random.Random(2130)
        kinds = (*HERD, *HERD, "general-purpose", "herd-builder", None, 4)
        for _ in range(250):
            kind, value, entry = rng.choice(kinds), rng.choice(VALUES), rng.choice(ENTRYPOINTS)
            ok = kind not in HERD or value is False or (value is ABSENT and entry != "sdk-cli")
            self.assertEqual(self.spawn(kind, value, entry) is None, ok, (kind, value, entry))

    def test_seeded_stops_match_a_plain_rule(self):
        rng = random.Random(2131)
        for _ in range(60):
            tasks = [rng.choice((*JUNK, running(HERD[0]), running(HERD[1]))) for _ in range(rng.randrange(4))]
            waits = any(t in (running(HERD[0]), running(HERD[1])) for t in tasks)
            (self.root / ".herd/tasks/t1/gate_blocks").unlink(missing_ok=True)
            self.assertEqual(self.stop(tasks) is None, waits, tasks)


class TestOtherReading(GuardCalls):
    def test_every_form_of_the_spawn_input_is_served(self):
        for kind in HERD:
            self.assertIsNone(self.spawn(kind), "omitted, interactive")
            self.assertIsNone(self.spawn(kind, False), "false, CLAUDE_CODE_FORK_SUBAGENT=0")
            self.assertIsNone(self.spawn(kind, False, "sdk-cli"), "false, headless")
            self.assertDenied(self.spawn(kind, True), "true")


class TestSpikeNote(GuardCalls):
    def blocks(self):
        return [json.loads(b) for b in re.findall(r"```json\n(.*?)\n```", SPIKE.read_text(), re.S)]

    def test_note_quotes_the_logged_inputs_without_private_paths(self):
        text = SPIKE.read_text()
        for word in ("2.1.332", "CLAUDE_CODE_FORK_SUBAGENT", "sdk-cli", "foreground", "background"):
            self.assertIn(word, text)
        self.assertNotRegex(text, r"/Users/|-Users-|/var/folders|-var-folders")
        pre = [b["tool_input"] for b in self.blocks() if b.get("hook_event_name") == "PreToolUse"]
        self.assertTrue(any("run_in_background" not in i and i["subagent_type"] in HERD for i in pre))
        self.assertTrue(any(i.get("run_in_background") is False for i in pre))
        status = {b["tool_response"]["status"] for b in self.blocks() if b.get("hook_event_name") == "PostToolUse"}
        self.assertLessEqual({"async_launched", "completed"}, status)

    def test_the_quoted_inputs_replay_through_the_guard_and_gate(self):
        pre = next(b for b in self.blocks() if b.get("hook_event_name") == "PreToolUse"
                   and "run_in_background" not in b["tool_input"])
        stop = next(b for b in self.blocks() if b.get("hook_event_name") == "Stop" and b.get("background_tasks"))
        self.assertIsNone(self.spawn(pre["tool_input"]["subagent_type"]))
        self.assertIsNone(self.stop(stop["background_tasks"]))


class TestDocs(Base):
    def test_spawn_lines_and_descriptions_say_what_to_do_without_the_parameter(self):
        lines = (ROOT / "plugin/skills/run/SKILL.md").read_text().splitlines()
        texts = [next(x for x in lines if x.startswith(s)) for s in ("- `Design: spawn", "- `Build: spawn")]
        for name in ("herd-designer", "herd-builder"):
            text = (ROOT / f"plugin/agents/{name}.md").read_text()
            texts.append(re.search(r"^description: (.*)$", text, re.M).group(1))
        for text in texts:
            self.assertIn("`run_in_background: false`", text)
            self.assertIn("completion notification", text)

    def test_how_it_works_names_the_rule_and_the_gate_wait(self):
        text = (ROOT / "docs/how-it-works.md").read_text()
        for word in ("sdk-cli", "background_tasks", "s7-interactive-spawn.md"):
            self.assertIn(word, text)
