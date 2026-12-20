"""What `herd done` refuses on (problems, attack_problems, missing_programs): tests for what the mutation run of issue
#157 found no test would catch (`python3 tests/mutate.py done`). Stored evidence is given directly, so each test
pins one rule and its message."""
import unittest
from unittest import mock

from scripts import herd

PASS = {"id": "C1", "text": "t", "status": "passing", "source": "agent-proposed"}
PROG = {"collision": {"refuses": "r"}, "one-bad-part": {"refuses": "r"}, "other-reading": {"example": "e", "expect": "x"}}
ATTACKS_OK = [{"attack": a, "status": "passing", "check": "c", "at": "x", **PROG.get(a, {})} for a in herd.ATTACKS]


def evidence(**kw):
    ev = {"results": [PASS], "summary": {"passing": 1}, "route": "quick", "attacks": ATTACKS_OK}
    ev.update(kw)
    return ev


class Done(unittest.TestCase):
    def problems(self, ev, notes=(), design=()):
        with mock.patch.object(herd, "load_evidence", return_value=ev), \
                mock.patch.object(herd, "_stale", return_value=False), \
                mock.patch.object(herd, "load_notes", return_value=list(notes)), \
                mock.patch.object(herd, "design_problems", return_value=list(design)) as d, \
                mock.patch.object(herd, "_dir", return_value="/r/.herd/tasks/t1"):
            out = herd.problems("/r", "t1")
        return out, d


class TestProblems(Done):
    def test_unchecked_criteria_are_not_a_refusal_and_a_failing_one_is(self):  # reported as 0 of N proven
        unchecked = {**PASS, "status": "unchecked"}
        self.assertEqual(self.problems(evidence(results=[PASS, unchecked]))[0], [])
        self.assertEqual(self.problems(evidence(results=[unchecked], summary={"passing": 0}))[0],  # issue #410
                         ["no criterion is proven: none has a check that ran and passed; give the criteria runnable checks"])
        fail = {**PASS, "status": "failing"}
        self.assertEqual(self.problems(evidence(results=[fail], summary={"passing": 0}))[0], ["C1 is failing: t"])

    def test_lost_red_files_are_named(self):
        tail = (" in /r/.herd/tasks/t1 is missing or unreadable, so red first and the criteria freeze are lost: "
                "restore it, or cancel and start a new task")
        self.assertEqual(self.problems(evidence(red_unreadable=["red.json", "frozen.json"]))[0],
                         ["red.json, frozen.json" + tail])
        self.assertEqual(self.problems(evidence(red_unreadable=True))[0], ["red.json or frozen.json" + tail])

    def test_red_first_not_proven_messages(self):
        end = (". If that was deliberate, say why with `herd note --late-red \"<why>\"`; it shows in the report and "
               "the PR")
        code = [f"f{i}.py" for i in range(7)]
        cases = [(evidence(red={"code_before": code}), "f0.py, f1.py, f2.py, f3.py, f4.py changed before the first verify"),
                 (evidence(red={"stashed": True}),
                  "a git stash was made on this branch between `herd init` and the first verify"),
                 (evidence(legacy=True), "start.json is missing (the task started before Herd 0.4.0, or the file was "
                                         "deleted), so it cannot be checked")]
        for ev, what in cases:
            with self.subTest(what=what):
                self.assertEqual(self.problems(ev)[0], [f"red first not proven: {what}" + end])
                self.assertEqual(self.problems(ev, notes=[{"kind": "late-red"}])[0], [])

    def test_human_change_message(self):
        self.assertEqual(self.problems(evidence(human_changed=[("C1", "changed")]))[0], [
            "human criterion C1 changed after the first verify: restore it exactly as the human wrote it; if the "
            "human changed it, record their words with `herd note --human-change \"C1: <the human's words, quoting "
            "the new text>\"`"])

    def test_standard_route_asks_design_problems_of_this_task(self):
        out, design = self.problems(evidence(route="standard"), design=["design is missing"])
        self.assertEqual(out, ["design is missing"])
        design.assert_called_once_with("/r", "t1")


class TestAttackProblems(Done):
    def test_missing_attacks_message(self):
        ev = evidence(route="standard", attacks=[a for a in ATTACKS_OK if a["attack"] != "collision"])
        self.assertEqual(self.problems(ev)[0], [
            "adversarial pass incomplete (skills/run/adversarial.md): collision (no passing command): "
            f"{herd.ATTACKS['collision']}. Log each with `herd note --tried --attack <name> --check \"<command>\" "
            "\"what it shows\"`, then run `herd verify`"])

    def test_two_missing_attacks_are_joined(self):
        ev = evidence(route="standard", attacks=[])
        self.assertIn(f"{herd.ATTACKS['bad-input']}; ", self.problems(ev)[0][0])

class TestMissingPrograms(unittest.TestCase):
    def ev(self, **other):
        attacks = [{"attack": "collision", "refuses": "r", "status": "passing"},
                   {"attack": "one-bad-part", "refuses": "r", "status": "passing"},
                   {"attack": "other-reading", "example": "e", "expect": "x", "status": "passing", **other}]
        return {"route": "standard", "risk": {"effective": "high"}, "attacks": attacks}

    def test_example_without_expect(self):
        self.assertEqual(herd.missing_programs(self.ev(expect=None)), [
            "other-reading has no --expect: log it again with `herd note --tried --attack other-reading --check \"<tests>\" "
            "--example \"<cmd>\" --expect \"<text>\" \"what it shows\"` (the input written as the human described it), "
            "then run `herd verify`"])

    def test_refuses_missing_with_covered_by(self):
        ev = self.ev()
        ev["attacks"][0] = {"attack": "collision", "covered_by": "C2", "status": "passing"}
        self.assertEqual(herd.missing_programs(ev)[0], (
            "collision has no --refuses: log it again with `herd note --tried --attack collision --covered-by C2 "
            f"--refuses \"<cmd>\" \"what it shows\"` ({herd.REQUIRED_PROGRAMS[0][2]}), then run `herd verify`"))


if __name__ == "__main__":
    unittest.main()
