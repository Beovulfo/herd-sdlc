"""Issue #298: nine format refusals that never fired are removed; the safety and designer refusals stay."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd

PLUGIN = Path(herd.__file__).resolve().parents[1]
REPO = PLUGIN.parent
REMOVED = ("no-passing-criterion", "required-empty", "coverage-empty", "inputs-left", "attack-unrun",
           "other-reading-na", "first-verify-answers", "owned-unconfirmed", "background-agent")
KEPT = ("guard-command", "guard-herd-state", "guard-session-log", "guard-herd-plugin", "red-files-lost",
        "human-not-verbatim", "answers-missing", "design-wrong-model", "design-stopped")
BARE = {"results": [{"id": "C1", "text": "t", "source": "human", "status": "unchecked"},
                    {"id": "C2", "text": "u", "source": "agent-proposed", "status": "passing"}],  # one proven (#410)
        "summary": {"passing": 0, "failing": 0, "unchecked": 1}, "route": "standard", "risk": {"effective": "high"},
        "inputs": [{"human": "h", "program": "p"}], "inputs_left": ["inputs #1: broken"], "owned": {"files": {}},
        "test_budget": "", "known_limits": "",
        "attacks": [{"attack": a, "status": "na", "text": "n/a: x", "at": "1"} for a in herd.ATTACKS]}
LATER = [{"kind": "tried", "attack": "collision", "text": "new", "check": "false", "at": "2"},
         {"kind": "owned-changed", "text": "why", "at": "2026-01-01T00:00:00+00:00"}]


class Inventory(unittest.TestCase):
    def test_removed_ids_are_gone_and_kept_ids_stay(self):
        ids = [r[0] for r in herd.RULES]
        self.assertEqual(set(ids) & set(REMOVED), set())
        self.assertEqual(set(KEPT) - set(ids), set())

    def test_recount_the_rules_output(self):
        out = subprocess.run([sys.executable, herd.__file__, "rules"], capture_output=True, text=True).stdout
        lines = re.findall(r"^  - ([a-z-]+):", out, re.M)
        groups = re.findall(r"^([a-z-]+): ", out, re.M)
        self.assertIn(f"{len(lines)} refusals in {len(groups)} groups", out)
        self.assertEqual(len(lines), len(set(lines)))


class NoLongerRefused(unittest.TestCase):
    def test_done_has_no_refusal_for_the_removed_triggers(self):
        with mock.patch.object(herd, "load_evidence", return_value=BARE), mock.patch.object(
                herd, "load_notes", return_value=LATER), mock.patch.object(
                herd, "_stale", return_value=False), mock.patch.object(herd, "design_problems", return_value=[]):
            self.assertEqual(herd.problems(Path("."), "x"), [])

    def test_a_background_herd_agent_is_not_denied(self):
        for value in (True, None):
            inp = {"subagent_type": "herd:herd-designer", "run_in_background": value}
            with mock.patch.dict("os.environ", {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
                self.assertIsNone(herd.guard(Path("."), {"tool_name": "Agent", "tool_input": inp}))

    def test_the_guard_hook_no_longer_matches_agent(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        for entry in hooks["PreToolUse"]:
            self.assertNotIn("Agent", entry["matcher"].split("|"))

    def test_bad_hook_input_is_one_exit_zero_never_a_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bad in ("", "{bad", "[1]", '{"tool_name":"Agent","tool_input":5}'):
                p = subprocess.run([sys.executable, herd.__file__, "guard"], cwd=tmp, input=bad,
                                   capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertNotIn("Traceback", p.stderr)


class StillRefused(unittest.TestCase):
    def test_lost_red_files_and_unquoted_human_criteria_still_refuse(self):
        ev = {**BARE, "red_unreadable": ["red.json"], "human_not_verbatim": ["C1"]}
        with mock.patch.object(herd, "load_evidence", return_value=ev), mock.patch.object(
                herd, "load_notes", return_value=[]), mock.patch.object(
                herd, "_stale", return_value=False), mock.patch.object(herd, "design_problems", return_value=[]):
            out = " ".join(herd.problems(Path("."), "x"))
        self.assertIn("red.json", out)
        self.assertIn("not a verbatim quote", out)


class Docs(unittest.TestCase):
    def test_changelog_lists_every_removed_and_kept_safety_id(self):
        entry = (REPO / "CHANGELOG.md").read_text(encoding="utf-8").split("## 0.19.0")[1].split("\n## ")[0]
        for rid in REMOVED + KEPT[:6]:
            self.assertIn(f"`{rid}`", entry, rid)
        self.assertIn("0 fires in 74 runs", entry)

    def test_no_shipped_text_names_a_removed_id_or_refusal(self):
        files = [*PLUGIN.rglob("*.md"), *PLUGIN.rglob("*.json"), *PLUGIN.rglob("*.py"),
                 REPO / "README.md", REPO / "docs" / "how-it-works.md"]
        gone = (*REMOVED, "owned change not confirmed", "refuses fewer", "refuses while these",
                "first `herd verify` refuses without it", "The guard denies `herd:herd-designer`",
                "the human's own message must state the reason", "recovered")
        for f in files:
            text = f.read_text(encoding="utf-8")
            for word in gone:
                self.assertNotIn(word, text, f"{f.name}: {word}")


if __name__ == "__main__":
    unittest.main()
