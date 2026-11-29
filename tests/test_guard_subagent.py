"""Issue #181: the guard on an Agent call made from a subagent, and the route docs say for an orchestrating agent."""
import json
import os
import re
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd
from tests.test_herd_guard import Base

ROOT = Path(__file__).resolve().parent.parent
SPIKE = ROOT / "docs/spikes/s6-subagent-agent-call.md"


def recorded():
    """The hook input recorded in the spike, as JSON."""
    block = re.search(r"```json\n(.*?)\n```", SPIKE.read_text(), re.S)
    return json.loads(block.group(1))


class TestSpike(unittest.TestCase):
    def test_spike_holds_a_subagent_agent_call_and_the_claude_code_version(self):
        hook = recorded()
        self.assertEqual(hook["hook_event_name"], "PreToolUse")
        self.assertEqual(hook["tool_name"], "Agent")
        self.assertTrue(hook["agent_id"] and hook["agent_type"])  # present only when a subagent calls
        self.assertIn("run_in_background", hook["tool_input"])
        self.assertRegex(SPIKE.read_text(), r"Claude Code \d+\.\d+\.\d+")


class TestGuardFromSubagent(Base):
    def setUp(self):  # headless: an omitted `run_in_background` is denied (issue #213)
        super().setUp()
        headless = mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"})
        headless.start()
        self.addCleanup(headless.stop)

    def hook(self, **change):
        hook = recorded()
        hook["cwd"] = str(self.root)
        hook["tool_input"] = {**hook["tool_input"], **change}
        return hook

    def test_foreground_herd_agent_from_a_subagent_is_allowed(self):
        self.assertIsNone(herd.guard(self.root, self.hook()))

    def test_denial_names_the_value_it_received(self):
        denied = herd.guard(self.root, self.hook(run_in_background=True))
        self.assertIn("received `run_in_background: true`", json.dumps(denied))
        hook = self.hook()
        del hook["tool_input"]["run_in_background"]
        denied = herd.guard(self.root, hook)
        self.assertIn("received no `run_in_background`", json.dumps(denied))
        self.assertIn("run_in_background: false", json.dumps(denied))


class TestDocs(unittest.TestCase):
    def test_run_skill_and_how_it_works_name_the_headless_route(self):
        for path in ("plugin/skills/run/SKILL.md", "docs/how-it-works.md"):
            text = (ROOT / path).read_text()
            self.assertIn('claude -p "/herd:run', text, path)
            self.assertRegex(text, r"orchestrating agent", path)
