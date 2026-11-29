"""Issue #219: a second look at the hand-solved cases against the request, before red."""
import json
import random
import string
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests import case_check_probe as probe
from tests.test_herd_cli import SKILLS, run_herd

PLUGIN = Path(__file__).resolve().parent.parent / "plugin"
AGENT = "herd:herd-checker"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dir = probe.setup(self.root)

    def red(self):
        return run_herd(self.root, "verify", "--red")

    def note(self, *args, text="seen"):
        return probe.note(self.root, *args, text=text)

    def ok(self, text="seen"):
        p = self.note("--verdict", "consistent", text=text)
        self.assertEqual(p.returncode, 0, p.stderr)

    def no(self, text="seen"):
        p = self.note("--verdict", "contradiction", "--case", probe.CASE, text=text)
        self.assertEqual(p.returncode, 0, p.stderr)

    def refused(self):
        p = self.red()
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("first verify refused", p.stderr)
        for name in ("red.json", "evidence.json", "frozen.json", "owned.json"):
            self.assertFalse((self.dir / name).exists(), name)
        return p.stderr

    def allowed(self):
        p = self.red()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue((self.dir / "red.json").exists())

    def edit(self, name=f"cases/{probe.CASE}.out", text="4\n"):
        path = self.dir / "owned" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def limits(self):
        return json.loads((self.dir / "evidence.json").read_text())["assumptions"]


class TestGate(Case):
    def test_refused_without_the_note_then_allowed(self):
        self.assertIn("herd case-brief", self.refused())
        self.ok()
        self.allowed()

    def test_plain_verify_is_refused_too(self):
        self.assertEqual(run_herd(self.root, "verify").returncode, 1)
        self.assertFalse((self.dir / "evidence.json").exists())

    def test_note_binds_to_the_case_set(self):
        for name, text in ((f"cases/{probe.CASE}.out", "4\n"), (f"cases/{probe.CASE}.in", "2 2\n"),
                           ("cases/more.in", "5\n")):
            self.ok()
            self.edit(name, text)
            self.refused()

    def test_brief_holds_request_criteria_and_each_case(self):
        self.edit("cases/two.in", "7 8\n")
        self.edit("cases/two.out", "15\n")
        p = run_herd(self.root, "case-brief")
        self.assertEqual(p.returncode, 0, p.stderr)
        for part in ("Add the numbers.", "C1", probe.CASE, "1 2", "two", "7 8", "15", "--case-check", "--verdict"):
            self.assertIn(part, p.stdout)

    def test_brief_without_cases_says_so(self):
        for f in (self.dir / "owned/cases").iterdir():
            f.unlink()
        p = run_herd(self.root, "case-brief")
        self.assertEqual(p.returncode, 1)
        self.assertIn("no case", p.stderr)


class TestSendBack(Case):
    def test_first_contradiction_sends_back(self):
        self.no("the output skips steps")
        self.assertIn(probe.CASE, self.refused())

    def test_second_consistent_leaves_no_limit(self):
        self.no("first point")
        self.edit()
        self.ok()
        self.allowed()
        self.assertEqual(self.limits(), [])

    def test_second_contradiction_is_final_and_shown(self):
        self.no("first point")
        self.edit()
        self.no("second point")
        self.allowed()
        want = f"Open after the second look, case {probe.CASE}: second point"
        self.assertEqual(self.limits(), [want])
        report = herd.report(herd.load_evidence(self.root, "t1"), herd.load_notes(self.root, "t1"))
        for body in (report, herd.pr_body(self.root, "t1")):
            self.assertIn("## Limits the design adds", body)
            self.assertIn(want, body)

    def test_a_later_note_never_erases_the_final_points(self):
        self.no("a")
        self.no("b")
        self.edit()
        self.ok()
        self.allowed()
        self.assertEqual(self.limits(), [f"Open after the second look, case {probe.CASE}: b"])


    def test_an_earlier_consistent_note_never_uses_up_the_send_back(self):
        self.ok()
        self.edit()
        self.no("first point")
        self.assertIn(probe.CASE, self.refused())
        self.no("second point")
        self.allowed()
        self.assertEqual(self.limits(), [f"Open after the second look, case {probe.CASE}: second point"])


class TestStructure(Case):
    def test_words_in_the_text_never_decide(self):
        rng = random.Random(219)
        words = ["consistent", "contradiction", "ok", "final", "approved", "wrong", "no", "--verdict"]
        for verdict in ["contradiction", "consistent"] * 3:
            (self.dir / "notes.jsonl").write_text(
                "".join(x for x in (self.dir / "notes.jsonl").read_text().splitlines(True) if "case-check" not in x))
            text = " ".join(rng.choices(words, k=5)).lstrip("-")
            self.no(text) if verdict == "contradiction" else self.ok(text)
            problem = herd.case_check_problem(self.root, "t1", herd.load_notes(self.root, "t1"))
            self.assertEqual(problem is None, verdict == "consistent", text)


class TestBadInput(Case):
    def refuses(self, *args, text="seen"):
        before = (self.dir / "notes.jsonl").read_text()
        p = self.note(*args, text=text)
        self.assertNotEqual(p.returncode, 0, args)
        self.assertNotIn("Traceback", p.stderr)
        self.assertTrue(p.stderr.strip())
        self.assertEqual((self.dir / "notes.jsonl").read_text(), before, args)

    def test_refused_notes_write_nothing(self):
        rng = random.Random(9)
        for args in ([], ["--verdict", ""], ["--verdict", "maybe"], ["--verdict", "Consistent"],
                     ["--verdict", "contradiction"], ["--verdict", "contradiction", "--case", ""],
                     ["--verdict", "contradiction", "--case", ","], ["--verdict", "contradiction", "--case", "nope"],
                     ["--verdict", "consistent", "--case", probe.CASE],
                     ["--verdict", "contradiction", "--case", f"{probe.CASE},nope"], ["--verdict"]):
            self.refuses(*args)
        for _ in range(20):
            junk = "".join(rng.choices(string.ascii_letters + "/.,;", k=rng.randrange(1, 12)))
            self.refuses("--verdict", "contradiction", "--case", junk)
            self.refuses("--verdict", junk)
        self.refuses("--verdict", "consistent", text=" ")

    def test_verdict_goes_only_with_case_check(self):
        for flag in ("--verdict", "--case"):
            p = run_herd(self.root, "note", "--decision", flag, "consistent", "x")
            self.assertNotEqual(p.returncode, 0)

    def test_no_case_means_nothing_to_note(self):
        for f in (self.dir / "owned/cases").iterdir():
            f.unlink()
        self.refuses("--verdict", "consistent")

    def test_brief_on_an_invalid_task_never_tracebacks(self):
        for text in ('goal = "g"\n', 'goal = "g"\n[[criteria]]\nid = "C1"\nsource = "agent-proposed"\ncheck = ""\n',
                     "oops = ["):
            (self.dir / "task.toml").write_text(text)
            p = run_herd(self.root, "case-brief")
            self.assertNotEqual(p.returncode, 0, text)
            self.assertNotIn("Traceback", p.stderr)
            self.assertTrue(p.stderr.strip())

    def test_non_utf8_case_never_tracebacks(self):
        (self.dir / "owned/cases" / f"{probe.CASE}.in").write_bytes(b"\xff\xfe")
        p = run_herd(self.root, "case-brief")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("unreadable", p.stdout)


def model(lines):
    """Separate code: the lines to run and what they must print. Stops before a step after a red that ran."""
    used, want, notes, case, ran, shown = [], [], [], 0, False, []
    for line in lines:
        if ran:
            break
        used.append(line)
        word, _, point = line.partition(" ")
        if word == "edit":
            case += 1
        elif word == "red":
            first = next((i for i, (w, _, _) in enumerate(notes) if w == "no"), None)
            ran = bool(notes) and notes[-1][2] == case and first != len(notes) - 1
            want.append("ran" if ran else "refused")
        else:
            notes.append((word, point, case))
            want.append("noted")
    if ran:
        points = [p for w, p, _ in notes if w == "no"][1:]
        shown = [f"limit: Open after the second look, case {probe.CASE}: {p}" for p in points]
    return used, want + shown


class TestRecount(unittest.TestCase):
    def test_random_sequences_match_a_separate_model(self):
        rng = random.Random(4)
        for _ in range(12):
            used, want = model([rng.choice(["red", "ok", f"no p{i}", "edit"]) for i in range(6)] + ["red"])
            with tempfile.TemporaryDirectory() as root:
                got = probe.steps(Path(root), probe.setup(root), used)
            self.assertEqual(got, want, used)


class TestRefusals(Case):
    def test_never_refused_without_a_case(self):
        for f in (self.dir / "owned/cases").iterdir():
            f.unlink()
        self.allowed()

    def test_verify_after_red_is_never_refused(self):
        self.ok()
        self.allowed()
        (self.dir / "notes.jsonl").write_text(
            "".join(x for x in (self.dir / "notes.jsonl").read_text().splitlines(True) if "case-check" not in x))
        self.assertNotIn("first verify refused", run_herd(self.root, "verify", "--fresh").stderr)

    def test_random_case_sets_are_refused_exactly_when_an_in_file_exists(self):
        rng = random.Random(3)
        for _ in range(25):
            for f in sorted((self.dir / "owned").rglob("*"), reverse=True):
                f.unlink() if f.is_file() else f.rmdir()
            names = [rng.choice(["a", "b/c", "d"]) + rng.choice([".in", ".out", ".txt"]) for _ in range(rng.randrange(4))]
            for n in names:
                self.edit(n)
            problem = herd.case_check_problem(self.root, "t1", [])
            self.assertEqual(problem is not None, any(n.endswith(".in") for n in names), names)


class TestSpawn(unittest.TestCase):
    def test_skill_and_agent_text(self):
        skill = (SKILLS / "run" / "SKILL.md").read_text()
        line = next(x for x in skill.splitlines() if AGENT in x)
        for part in ("`Design:`", "model", "`run_in_background: false`", "completion notification"):
            self.assertIn(part, line)
        agent = (PLUGIN / "agents" / "herd-checker.md").read_text()
        for part in ("name: herd-checker\n", "run_in_background: false", "completion notification", "case-brief"):
            self.assertIn(part, agent)
        self.assertIn("herd-checker", (PLUGIN / "agents" / "herd-designer.md").read_text())

    def test_guard_denies_a_background_checker_and_the_gate_waits(self):
        call = {"tool_name": "Agent", "tool_input": {"subagent_type": AGENT, "run_in_background": True}}
        self.assertIsNotNone(herd.guard(None, call))
        call["tool_input"]["run_in_background"] = False
        self.assertIsNone(herd.guard(None, call))
        self.assertTrue(herd._herd_running(
            {"background_tasks": [{"type": "subagent", "status": "running", "agent_type": AGENT}]}))


if __name__ == "__main__":
    unittest.main()
