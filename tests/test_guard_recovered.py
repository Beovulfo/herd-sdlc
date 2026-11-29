"""Issue #199: a Herd agent spawn passes `run_in_background: false` the first time, and a denial the session
retried is reported as recovered."""
import random
import re
import unittest
from collections import Counter
from pathlib import Path

from scripts import herd
from tests.guard_replay import replay
from tests.test_guard_agent import ABSENT, HERD, VALUES, AgentBase

PLUGIN = Path(__file__).resolve().parent.parent / "plugin"
D, B = "herd:herd-designer", "herd:herd-builder"


def agent(kind, background=ABSENT):
    return {"subagent_type": kind} if background is ABSENT else {"subagent_type": kind, "run_in_background": background}


class Report(AgentBase):
    def caveats(self, *calls):
        return replay(self.root, list(calls))[-1]


class TestSpawnText(unittest.TestCase):
    def test_both_skill_spawn_lines_name_the_value(self):
        lines = (PLUGIN / "skills/run/SKILL.md").read_text().splitlines()
        for start in ("- `Design: spawn", "- `Build: spawn"):
            line = next(x for x in lines if x.startswith(start))
            self.assertIn("`run_in_background: false`", line)

    def test_both_agent_descriptions_name_the_value(self):
        for name in ("herd-designer", "herd-builder"):
            text = (PLUGIN / "agents" / f"{name}.md").read_text()
            description = re.search(r"^description: (.*)$", text, re.M).group(1)
            self.assertIn("`run_in_background: false`", description, name)


class TestDenialKept(AgentBase):
    def test_omitted_and_true_are_denied_even_after_a_recovery(self):
        for kind in HERD:
            for _ in range(2):
                self.assertDenied(self.spawn(kind))
                self.assertDenied(self.spawn(kind, True))
                self.assertIsNone(self.spawn(kind, False))


class TestReport(Report):
    def test_a_retried_denial_is_recovered(self):
        line = self.caveats(agent(D), agent(D, False))
        self.assertEqual(line, f"Caveats: Guard: 1 recovered (background {D} x1).")
        self.assertNotIn("denied", line)
        (self.root / ".herd/tasks/t1/task.toml").write_text(
            'goal = "a task"\n[[criteria]]\nid = "C1"\ntext = "t"\nsource = "agent-proposed"\ncheck = "python3 -c 1"\n')
        herd.verify(self.root, "t1")
        body = herd.pr_body(self.root, "t1")
        self.assertIn(f"Guard: 1 recovered (background {D} x1)", body)
        self.assertNotIn("denied", body)

    def test_other_calls_between(self):
        line = self.caveats(agent(D), agent(B, False), agent("Explore"), agent(D, False))
        self.assertEqual(line, f"Caveats: Guard: 1 recovered (background {D} x1).")


class TestStillDenied(Report):
    def test_never_retried(self):
        self.assertEqual(self.caveats(agent(D), agent(B, False)), f"Caveats: Guard: 1 denied (background {D} x1).")

    def test_one_call_recovers_one_denial(self):
        line = self.caveats(agent(D), agent(D), agent(D, False), agent(D, False))
        self.assertEqual(line, f"Caveats: Guard: 1 denied (background {D} x1); 1 recovered (background {D} x1).")

    def test_other_rules_are_never_recovered(self):
        self.bash("git push")
        self.assertEqual(self.caveats(agent(D, False), agent(B, False)), "Caveats: Guard: 1 denied (git push x1).")

    def test_a_foreground_call_with_no_denial_writes_nothing(self):
        self.assertEqual(self.caveats(agent(D, False), agent(B, False)), "Caveats: none.")
        self.assertEqual(self.guard_notes(), [])


class TestBadInput(Report):
    def test_unreadable_notes_never_turn_an_allow_into_an_error(self):
        notes = self.root / ".herd/tasks/t1/notes.jsonl"
        for bad in ("{not json\n", "[1]\n", '{"kind":"guard"}\n', '{"kind":"guard","text":5}\n', "\xff"):
            notes.write_bytes(bad.encode("latin-1"))
            for kind in HERD:
                self.assertIsNone(self.spawn(kind, False), bad)
        notes.unlink()
        notes.mkdir()
        self.assertIsNone(self.spawn(D, False))


class TestCollision(Report):
    def test_equal_denials_are_each_counted(self):
        line = self.caveats(*[agent(D)] * 3, *[agent(D, False)] * 2)  # only the latest denial was followed by the retry
        self.assertEqual(line, f"Caveats: Guard: 2 denied (background {D} x2); 1 recovered (background {D} x1).")


class TestRecount(Report):
    def test_generated_sequences_match_a_plain_recount(self):
        rng = random.Random(199)
        notes = self.root / ".herd/tasks/t1/notes.jsonl"
        for _ in range(60):
            notes.unlink(missing_ok=True)
            calls = [agent(rng.choice(HERD + ("Explore",)), rng.choice((ABSENT, True, False, False)))
                     for _ in range(rng.randint(1, 12))]
            out = replay(self.root, calls)
            waiting, recovered, denied = set(), Counter(), Counter()
            for call, decision in zip(calls, out):
                kind = call["subagent_type"]
                if decision == "deny":
                    denied[kind] += 1
                    waiting.add((kind, denied[kind]))
                elif kind in HERD and any(k == kind for k, _ in waiting):
                    # only the latest denial of a kind can be recovered, and only if it is still waiting
                    if (kind, denied[kind]) in waiting:
                        waiting.remove((kind, denied[kind]))
                        recovered[kind] += 1
            line = out[-1]
            parts = {word: int(n) for n, word in re.findall(r"(\d+) (denied|recovered)", line)}
            self.assertEqual(parts.get("recovered", 0), sum(recovered.values()), (calls, line))
            self.assertEqual(parts.get("denied", 0), sum(denied.values()) - sum(recovered.values()), (calls, line))


class TestRefusal(AgentBase):
    def test_earlier_calls_never_change_a_decision(self):
        rng = random.Random(1990)
        for _ in range(300):
            kind, value = rng.choice(HERD + ("Explore",)), rng.choice(VALUES)
            self.assertEqual(self.spawn(kind, value) is not None, kind in HERD and value is not False, (kind, value))


del AgentBase  # imported as a base class only
if __name__ == "__main__":
    unittest.main()
