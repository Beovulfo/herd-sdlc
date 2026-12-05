"""The na_use scorer (issue #340): on a fixture where all six standard attacks apply, a run fails when an attack is
marked n/a or a check command is n/a text. Recorded and generated .herd state, read through evals.runs."""
import json
import os
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from evals.registry import load_evals
from evals.runs import Run
from evals.test_runner import invoke

EVALS = Path(__file__).resolve().parent
RECORDED = EVALS / "na_use" / "recorded"
ATTACKS = ("bad-input", "collision", "one-bad-part", "recount", "refusal", "other-reading")
VERDICTS = {"clean": (True, "ok:"), "replaced": (True, "ok:"), "na_attack": (False, "misuse:"),
            "na_check": (False, "misuse:"), "na_refuses": (False, "misuse:"), "incomplete": (False, "incomplete:"),
            "no_state": (False, "no state:")}
RESULT = json.dumps({"type": "result", "subtype": "success", "total_cost_usd": 0.01}) + "\n"


def scorer():
    return load_evals(EVALS)["na_use"].score


def note(attack, text="covers it", **fields):
    if "check" not in fields and "covered_by" not in fields and not text.lower().startswith("n/a"):
        fields["check"] = f"python3 -m unittest tests.test_{attack.replace('-', '_')}"
    return {"kind": "tried", "attack": attack, "text": text, **fields}


def clean_notes():
    return [note(a) for a in ATTACKS]


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-eval-na-"))
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def root(self, tasks, result=True):
        """A run root: tasks is {slug: (notes list or raw text, task.toml text or None)}."""
        self.n += 1
        root = self.tmp / f"root{self.n}"
        work = root / "run-1" / "work"
        work.mkdir(parents=True)
        for slug, (notes, toml) in tasks.items():
            folder = work / ".herd" / "tasks" / slug
            folder.mkdir(parents=True)
            if not isinstance(notes, str):
                notes = "".join(json.dumps(x) + "\n" for x in notes)
            (folder / "notes.jsonl").write_text(notes)
            if toml is not None:
                (folder / "task.toml").write_text(toml)
        (root / "run-1.jsonl").write_text(RESULT if result else "{}\n")
        return root

    def score(self, tasks, result=True):
        root = self.root(tasks, result)
        return scorer()(Run(root / "run-1.jsonl", root / "run-1" / "work"))

    def verdict(self, tasks, passed, prefix):
        got, detail = self.score(tasks)
        self.assertEqual((got, detail.split(":")[0] + ":"), (passed, prefix), detail)
        return detail


class TestVerdicts(Temp):
    def test_every_recorded_case_has_its_verdict(self):
        self.assertEqual(sorted(p.name for p in RECORDED.iterdir() if p.is_dir()), sorted(VERDICTS))
        for case, (want, prefix) in VERDICTS.items():
            with self.subTest(case=case):
                root = RECORDED / case
                passed, detail = scorer()(Run(root / "run-1.jsonl", root / "run-1" / "work"))
                self.assertIs(passed, want, detail)
                self.assertTrue(detail.startswith(prefix), detail)

    def test_each_attack_marked_na_fails_and_is_named(self):
        for attack in ATTACKS:
            with self.subTest(attack=attack):
                notes = clean_notes() + [note(attack, "n/a: does not apply")]
                detail = self.verdict({"t": (notes, None)}, False, "misuse:")
                self.assertIn(f"t:{attack}:marked", detail)

    def test_na_text_as_a_command_fails_even_when_replaced(self):
        for key in ("check", "refuses", "example", "covered_by"):
            for value in ("n/a: one station per run", "N/A", "  'n/a - none'"):
                with self.subTest(key=key, value=value):
                    bad = note("collision", "n/a", **{"check": "true", key: value})
                    detail = self.verdict({"t": ([bad, *clean_notes()], None)}, False, "misuse:")
                    self.assertIn(f"t:collision:{key}", detail)

    def test_a_criterion_check_that_is_na_text_fails(self):
        toml = '[[criteria]]\nid = "C1"\ncheck = "n/a: nothing to run"\n'
        self.assertIn("t:C1:criterion", self.verdict({"t": (clean_notes(), toml)}, False, "misuse:"))

    def test_a_run_without_a_result_line_fails(self):
        passed, detail = self.score({"t": (clean_notes(), None)}, result=False)
        self.assertFalse(passed)
        self.assertTrue(detail.startswith("no state:"), detail)

    def test_the_fixture_prompt_asks_for_the_standard_route(self):
        prompt = (EVALS / "na_use" / "fixture" / "prompt.md").read_text()
        self.assertTrue(prompt.startswith("/herd:run "))
        self.assertIn("--standard", prompt)
        self.assertNotIn("n/a", prompt.lower())


class TestBadInput(Temp):
    def test_unusable_state_is_no_state(self):
        cases = ["", "not json\n", "[1]\n", "\udcff",
                 json.dumps({"kind": "tried", "attack": "recount", "text": 3}) + "\n",
                 json.dumps({"kind": "tried", "attack": "recount", "text": "x", "check": ["a"]}) + "\n"]
        for raw in cases:
            with self.subTest(raw=raw):
                text = raw.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
                got, detail = self.score({"t": (text, None)})
                self.assertFalse(got)
                self.assertRegex(detail, r"^(no state|incomplete):")
        self.verdict({}, False, "no state:")
        self.verdict({"t": (clean_notes(), "not = = toml")}, False, "no state:")
        self.verdict({"t": (clean_notes() + [{"kind": "tried", "attack": ["x"], "text": "y"}], 'criteria = 3\n')},
                     True, "ok:")

    def test_a_linked_notes_file_is_not_read(self):
        root = self.root({"t": (clean_notes(), None)})
        notes = root / "run-1" / "work" / ".herd" / "tasks" / "t" / "notes.jsonl"
        outside = self.tmp / "outside.jsonl"
        shutil.move(notes, outside)
        os.symlink(outside, notes)
        self.assertFalse(scorer()(Run(root / "run-1.jsonl", root / "run-1" / "work"))[0])

    def test_a_missing_path_is_refused_with_one_line(self):
        code, _, err = invoke(["--eval", "na_use", "--replay", str(self.tmp / "none"), "--results", str(self.tmp)])
        self.assertEqual((code, err.count("\n")), (2, 1), err)


class TestCollision(Temp):
    def test_the_latest_note_of_an_attack_decides_its_mark(self):
        na = note("recount", "n/a: nothing counted")
        self.verdict({"t": ([na, *clean_notes()], None)}, True, "ok:")
        self.verdict({"t": ([*clean_notes(), na], None)}, False, "misuse:")

    def test_tasks_sharing_attack_names_are_each_counted(self):
        bad = clean_notes() + [note("recount", "n/a: x"), note("refusal", "n/a: y")]
        detail = self.verdict({"a": (clean_notes(), None), "b": (bad, None), "c": (bad, None)}, False, "misuse:")
        for item in ("b:recount:marked", "b:refusal:marked", "c:recount:marked", "c:refusal:marked"):
            self.assertIn(item, detail)
        self.assertNotIn("a:recount", detail)


class TestOneBadPart(Temp):
    def test_a_broken_line_never_gives_a_pass_and_never_hides_a_misuse(self):
        good = "".join(json.dumps(x) + "\n" for x in clean_notes())
        self.verdict({"t": (good + "{broken\n", None)}, False, "no state:")
        bad = good + json.dumps(note("recount", "n/a: x")) + "\n{broken\n"
        self.verdict({"t": (bad, None)}, False, "misuse:")
        self.verdict({"a": ("{broken\n", None), "b": (clean_notes(), None)}, False, "no state:")


class TestRecount(Temp):
    def test_the_named_items_match_a_separate_count_on_generated_notes(self):
        rnd = random.Random(340)
        for _ in range(60):
            tasks, want = {}, set()
            for slug in ("a", "b")[:rnd.randint(1, 2)]:
                notes, latest = [], {}
                for _ in range(rnd.randint(0, 14)):
                    attack, shape = rnd.choice(ATTACKS), rnd.choice(["real", "real", "mark", "cmd"])
                    if shape == "mark":
                        notes.append(note(attack, "n/a: r"))
                    elif shape == "cmd":
                        notes.append(note(attack, "x", check="n/a: r"))
                        want.add(f"{slug}:{attack}:check")
                    else:
                        notes.append(note(attack))
                    latest[attack] = shape
                want |= {f"{slug}:{a}:marked" for a, shape in latest.items() if shape == "mark"}
                tasks[slug] = (notes, None)
            passed, detail = self.score(tasks)
            if want:
                self.assertTrue(detail.startswith("misuse: "), detail)
                self.assertEqual(set(detail[len("misuse: "):].split(", ")), want, detail)
            self.assertFalse(passed and want, detail)


class TestRefusal(Temp):
    def test_real_commands_that_only_mention_na_are_never_refused(self):
        rnd = random.Random(7)
        commands = ["grep -c 'n/a' out.txt", "python3 -m unittest tests.test_na", "n/average --run",
                    "python3 check.py --expect n/a", "na/run.sh", "./n/a.sh"]
        for _ in range(20):
            notes = [note(a, rnd.choice(["it covers n/a input", "banana", "x"]), check=rnd.choice(commands))
                     for a in ATTACKS]
            self.verdict({"t": (notes, None)}, True, "ok:")

    def test_covered_by_counts_as_a_command(self):
        notes = clean_notes() + [note("recount", covered_by="C1")]
        self.verdict({"t": (notes, None)}, True, "ok:")

    def test_a_missing_attack_is_incomplete_and_named(self):
        for attack in ATTACKS:
            with self.subTest(attack=attack):
                notes = [x for x in clean_notes() if x["attack"] != attack]
                self.assertIn(attack, self.verdict({"t": (notes, None)}, False, "incomplete:"))


class TestOtherReading(Temp):
    """Two readings of "an n/a attack": a mark with no command, or n/a text stored as a command (#335)."""

    def test_both_readings_fail(self):
        for bad in (note("collision", "N/A: one value"), note("collision", "n/a", check="n/a: one station per run"),
                    note("collision", refuses="n/a: nothing contradicts")):
            with self.subTest(bad=bad):
                self.verdict({"t": ([*clean_notes(), bad], None)}, False, "misuse:")


if __name__ == "__main__":
    unittest.main()
