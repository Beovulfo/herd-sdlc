"""Issue #213: an interactive terminal omits `run_in_background` and runs the spawn in the background. The guard allows
the omitted value outside headless sessions and denies it in headless ones."""
import json
import os
import random
import re
from pathlib import Path
from unittest import mock

from scripts import herd
from tests.test_herd_guard import Base

ROOT = Path(__file__).resolve().parent.parent
SPIKE = ROOT / "docs/spikes/s7-interactive-spawn.md"
HERD = ("herd:herd-designer", "herd:herd-builder")
KEY = "CLAUDE_CODE_ENTRYPOINT"
ENTRYPOINTS = (None, "cli", "sdk-cli", "", "claude-vscode", "sdk-cli-x", "SDK-CLI")
ABSENT = object()
VALUES = (ABSENT, False, True, None, 0, 1, "false", "False", "", [], {})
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


class GuardCalls(Base):
    def spawn(self, kind, value=ABSENT, entry=None):
        with entrypoint(entry):
            return herd.guard(self.root, {"cwd": str(self.root), "tool_name": "Agent",
                                          "tool_input": spawn_input(kind, value)})

    def guard_notes(self):
        return [n["text"] for n in herd.load_notes(self.root, "t1") if n.get("kind") == "guard"]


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


class TestBadInput(GuardCalls):
    def test_cli_never_shows_a_traceback(self):
        for raw in ("", "not json", "[1]", '{"tool_name": "Agent", "tool_input": 3}'):
            run = self.cli(raw)
            self.assertEqual(run.returncode, 0, raw)
            self.assertNotIn("Traceback", run.stderr)
        self.assertIsNone(self.spawn(HERD[0]))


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

    def test_how_it_works_names_the_spawn_rule(self):
        text = (ROOT / "docs/how-it-works.md").read_text()
        for word in ("sdk-cli", "s7-interactive-spawn.md"):
            self.assertIn(word, text)
