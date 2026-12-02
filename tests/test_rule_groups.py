"""Issue #241: the rule inventory (herd rules) and the benchmark-only switch for one rule group."""
import io
import os
import re
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from scripts import herd

SOURCE = Path(herd.__file__).read_text(encoding="utf-8")
SWITCH = {"HERD_BENCH_RUN": "1"}
VAR = "HERD_BENCH_RULES_OFF"
BG_AGENT = {"tool_name": "Agent", "tool_input": {"subagent_type": "herd:herd-designer", "run_in_background": True}}


def used_ids():
    """The ids passed to rule_on in the source, read with a plain regex (separate from herd's own table code)."""
    return re.findall(r"""rule_on\(\s*["']([a-z0-9-]+)["']""", SOURCE)


def run_cli(*args, env=None):
    base = {k: v for k, v in os.environ.items() if k not in (VAR, "HERD_BENCH_RUN")}
    return subprocess.run([sys.executable, herd.__file__, *args], capture_output=True, text=True,
                          env={**base, **(env or {})}, cwd=Path(herd.__file__).resolve().parents[2])


class RuleTable(unittest.TestCase):
    def test_ids_are_unique_and_each_has_one_known_group(self):
        ids = [r[0] for r in herd.RULES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(ids)
        for rid, group, what in herd.RULES:
            self.assertIn(group, herd.RULE_GROUPS, rid)
            self.assertTrue(what.strip(), rid)

    def test_every_group_has_a_refusal_and_a_meaning(self):
        for group, meaning in herd.RULE_GROUPS.items():
            self.assertTrue(meaning.strip(), group)
            self.assertTrue(any(r[1] == group for r in herd.RULES), group)

    def test_source_uses_exactly_the_listed_ids(self):
        listed = {r[0] for r in herd.RULES}
        used = set(used_ids())
        self.assertEqual(used - listed, set(), "rule_on ids missing from RULES")
        self.assertEqual(listed - used, set(), "RULES ids no refusal asks about")

    def test_each_refusal_family_has_a_group(self):
        for must in ("evidence", "red-first", "attacks", "guard"):
            self.assertIn(must, herd.RULE_GROUPS)


class RulesCommand(unittest.TestCase):
    def test_lists_every_group_and_refusal(self):
        r = run_cli("rules")
        self.assertEqual(r.returncode, 0, r.stderr)
        for rid, group, what in herd.RULES:
            self.assertIn(rid, r.stdout)
            self.assertIn(what, r.stdout)
        for group in herd.RULE_GROUPS:
            self.assertIn(group, r.stdout)
        self.assertEqual(len(re.findall(r"^\s+- ", r.stdout, re.M)), len(herd.RULES))

    def test_names_prints_one_group_per_line(self):
        r = run_cli("rules", "--names")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.split(), list(herd.RULE_GROUPS))

    def test_unknown_argument_is_one_message_no_traceback(self):
        r = run_cli("rules", "--bogus")
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stderr.strip())
        self.assertNotIn("Traceback", r.stderr)

    def test_unknown_switch_group_is_named(self):
        r = run_cli("rules", env={**SWITCH, VAR: "nope"})
        self.assertEqual(r.returncode, 0)
        self.assertIn("unknown group nope", r.stdout)


class Switch(unittest.TestCase):
    def test_each_group_switches_off_only_its_own_refusals(self):
        for group in herd.RULE_GROUPS:
            with mock.patch.dict(os.environ, {**SWITCH, VAR: group}):
                for rid, g, _ in herd.RULES:
                    self.assertEqual(herd.rule_on(rid), g != group, f"{rid} with {group} off")

    def test_ignored_without_the_benchmark_marker(self):
        for group in herd.RULE_GROUPS:
            with mock.patch.dict(os.environ, {VAR: group}):
                os.environ.pop("HERD_BENCH_RUN", None)
                self.assertTrue(all(herd.rule_on(r[0]) for r in herd.RULES), group)
            with mock.patch.dict(os.environ, {VAR: group, "HERD_BENCH_RUN": "0"}):
                self.assertTrue(all(herd.rule_on(r[0]) for r in herd.RULES), group)

    def test_all_on_by_default_and_with_an_unknown_group(self):
        with mock.patch.dict(os.environ, {"HERD_BENCH_RUN": "1"}):
            os.environ.pop(VAR, None)
            self.assertTrue(all(herd.rule_on(r[0]) for r in herd.RULES))
        with mock.patch.dict(os.environ, {**SWITCH, VAR: "nope"}):
            self.assertTrue(all(herd.rule_on(r[0]) for r in herd.RULES))

    def test_guard_denial_stops_only_with_the_group_off_in_a_benchmark_run(self):
        group = next(g for rid, g, _ in herd.RULES if rid == "background-agent")
        root = Path(os.getcwd())
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("HERD_BENCH_RUN", None)
            os.environ.pop(VAR, None)
            self.assertEqual(herd.guard(root, BG_AGENT)["hookSpecificOutput"]["permissionDecision"], "deny")
            os.environ[VAR] = group  # the switch alone: still denied
            self.assertEqual(herd.guard(root, BG_AGENT)["hookSpecificOutput"]["permissionDecision"], "deny")
            os.environ["HERD_BENCH_RUN"] = "1"
            self.assertIsNone(herd.guard(root, BG_AGENT))
            os.environ[VAR] = next(g for g in herd.RULE_GROUPS if g != group)  # another group off: still denied
            self.assertEqual(herd.guard(root, BG_AGENT)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_no_evidence_refusal_follows_its_group(self):
        group = next(g for rid, g, _ in herd.RULES if rid == "no-evidence")
        buf = io.StringIO()
        with mock.patch.object(herd, "load_evidence", return_value=None), mock.patch.object(
                herd, "load_notes", return_value=[]), redirect_stdout(buf), redirect_stderr(buf):
            self.assertEqual(herd.problems(Path("."), "x"), ["no evidence yet: run `herd verify`"])
            with mock.patch.dict(os.environ, {VAR: group}):  # no marker: unchanged
                self.assertEqual(herd.problems(Path("."), "x"), ["no evidence yet: run `herd verify`"])
            with mock.patch.dict(os.environ, {**SWITCH, VAR: group}):
                self.assertEqual(herd.problems(Path("."), "x"), [])


if __name__ == "__main__":
    unittest.main()
