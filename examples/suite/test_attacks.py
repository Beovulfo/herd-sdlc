"""Hostile checks for report.py, run as a program. Inputs and expected numbers are built here,
without importing report.py. Run from examples/suite: python3 -m unittest test_attacks
"""
import copy
import json
import math
import random
import re
import subprocess
import sys
import tempfile
import time
import unittest
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "report.py"
TOP = ["task", "arm", "model", "herd", "claude_code", "runs"]
RUN = ["run", "quality", "quality_max", "fully_correct", "bad_inputs", "bad_inputs_max", "usd", "minutes"]


def make_run(i, rng, qmax=48):
    bmax = rng.randint(0, 9)
    return {"run": f"r{i}", "quality": rng.choice([0, qmax, rng.uniform(0, qmax)]), "quality_max": qmax,
            "fully_correct": rng.random() < 0.5, "bad_inputs": rng.randint(0, bmax), "bad_inputs_max": bmax,
            "usd": rng.uniform(0, 5), "minutes": rng.uniform(0, 90)}


def make_arm(task="t", arm="a", n=3, seed=1, qmax=48):
    rng = random.Random(seed)
    return {"task": task, "arm": arm, "model": "m", "herd": None, "claude_code": "2.0.0",
            "runs": [make_run(i, rng, qmax) for i in range(n)]}


@lru_cache(maxsize=None)
def t_crit(df):
    """Two-sided 95% t value, by integrating the density (not the table in report.py)."""
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)

    def area(x, steps=2000):
        h = x / steps
        total = 0.0
        for i in range(steps + 1):
            w = 1 if i in (0, steps) else 4 if i % 2 else 2
            total += w * c * (1 + (i * h) ** 2 / df) ** (-(df + 1) / 2)
        return total * h / 3

    lo, hi = 0.0, 20.0
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if area(mid) < 0.475 else (lo, mid)
    return round(lo, 3)


def mean_sd(xs):
    m = math.fsum(xs) / len(xs)
    return m, math.sqrt(math.fsum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def parse_report(text):
    """{(task, arm): cells} plus the task and arm order as printed."""
    rows, order, task = {}, [], None
    for line in text.split("\n"):
        if line.startswith("## "):
            task = line[3:]
        elif line.startswith("| ") and not line.startswith(("| Arm |", "| --- |")):
            cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)[1:-1]]
            assert (task, cells[0]) not in rows, "row printed twice"
            rows[(task, cells[0])] = cells
            order.append((task, cells[0]))
    return rows, order


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.count = 0

    def write(self, data, text=None, encoding="utf-8"):
        self.count += 1
        path = self.dir / f"f{self.count}.json"
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(json.dumps(data) if text is None else text, encoding=encoding)
        return str(path)

    def run_report(self, *args):
        self.assertTrue(SCRIPT.is_file(), "report.py does not exist")
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, encoding="utf-8", timeout=20)

    def ok(self, *args):
        p = self.run_report(*args)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout

    def refused(self, *args):
        out = self.dir / "refused.md"
        p = self.run_report(*args, "--out", str(out))
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertEqual(len(p.stderr.strip().split("\n")), 1, p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertEqual(p.stdout, "")
        self.assertFalse(out.exists(), "--out written despite refusal")
        return p.stderr

    def recount(self, arms):
        """Run the report on these arm objects and recompute every cell from the inputs."""
        text = self.ok(*[self.write(a) for a in arms])
        rows, order = parse_report(text)
        self.assertEqual(order, sorted((a["task"], a["arm"]) for a in arms))
        self.assertEqual([x[3:] for x in text.split("\n") if x.startswith("## ")], sorted({a["task"] for a in arms}))
        for a in arms:
            r, n = a["runs"], len(a["runs"])
            c = rows[(a["task"], a["arm"])]
            self.assertEqual(len(c), 9)
            self.assertEqual(c[1], str(n))
            m, sd = mean_sd([x["quality"] for x in r])
            half = t_crit(n - 1) * sd / math.sqrt(n)
            lo, hi = c[4].strip("[]").split(", ")
            for printed, want in ((c[2], m), (c[3], sd), (lo, m - half), (hi, m + half)):
                self.assertRegex(printed, r"^-?\d+\.\d\d$")
                self.assertAlmostEqual(float(printed), want, delta=0.0051)
            self.assertEqual(c[5], f"{sum(x['fully_correct'] for x in r)} of {n}")
            self.assertEqual(c[6], f"{sum(x['bad_inputs'] for x in r)} of {sum(x['bad_inputs_max'] for x in r)}")
            for cell, key, places in ((c[7], "usd", 3), (c[8], "minutes", 1)):
                got = cell.split(" ± ")
                for printed, want in zip(got, mean_sd([x[key] for x in r]), strict=True):
                    self.assertRegex(printed, rf"^\d+\.\d{{{places}}}$")
                    self.assertAlmostEqual(float(printed), want, delta=0.51 * 10 ** -places)
        return text


class KnownSample(Base):
    def test_hand_solved(self):
        data = make_arm("route", "plain")
        for run, q, full, bad, usd, mins in zip(data["runs"], [40, 44, 48], [False, False, True], [3, 4, 5],
                                                [0.1, 0.2, 0.3], [8, 10, 12], strict=True):
            run.update(quality=q, fully_correct=full, bad_inputs=bad, bad_inputs_max=6, usd=usd, minutes=mins)
        self.assertEqual(self.ok(self.write(data)).rstrip("\n").split("\n"), [
            "## route", "",
            "| Arm | Runs | Quality mean (of 48) | Quality sd | Quality 95% CI | Fully correct | Bad inputs handled | $ per run | Minutes per run |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            "| plain | 3 | 44.00 | 4.00 | [34.06, 53.94] | 1 of 3 | 12 of 18 | 0.200 ± 0.100 | 10.0 ± 2.0 |"])


class Recount(Base):
    def test_every_run_count_from_2_to_30(self):
        self.recount([make_arm("t", f"a{n:02d}", n, seed=n) for n in range(2, 31)])

    def test_random_families(self):
        for seed in range(8):
            rng = random.Random(seed)
            arms = []
            for task in rng.sample(["zeta", "Alpha", "bug fix", "r|x", "über", "b"], rng.randint(1, 4)):
                qmax = rng.choice([1, 6, 48, 1000])
                for arm in rng.sample(["plain", "Herd 0.18", "p|q", "z", "A"], rng.randint(1, 4)):
                    arms.append(make_arm(task, arm, rng.randint(2, 30), rng.random(), qmax))
            rng.shuffle(arms)
            self.recount(arms)

    def test_degenerate_values(self):
        same = make_arm(n=5)
        for run in same["runs"]:
            run.update(quality=0, quality_max=0, bad_inputs=0, bad_inputs_max=0, usd=0, minutes=0)
        self.recount([same])

    def test_fractional_max_in_header(self):
        self.assertIn("(of 0.5)", self.recount([make_arm(qmax=0.5)]))
        self.assertIn("(of 48)", self.recount([make_arm(qmax=48.0)]))


class Readings(Base):
    def test_one_task_per_command(self):
        self.recount([make_arm("only", "x", 10, 3), make_arm("only", "y", 10, 4)])

    def test_mixed_tasks_reused_arm_any_order(self):
        arms = [make_arm(t, a, 10, hash((len(t), len(a))) % 99) for a in ("herd", "plain") for t in ("c", "a", "b")]
        paths = [self.write(a) for a in arms]
        self.assertEqual(self.ok(*paths), self.ok(*reversed(paths)))
        self.assertEqual(parse_report(self.ok(*paths))[1], sorted((a["task"], a["arm"]) for a in arms))

    def test_number_and_layout_spellings(self):
        data = make_arm(n=2)
        data["herd"] = "0.18.1"
        for run in data["runs"]:
            run.update(quality=40, quality_max=48, usd=1, minutes=10)
        base = self.ok(self.write(data))
        text = json.dumps(data)
        spelled = text.replace('"quality": 40', '"quality": 4.0e1').replace('"quality_max": 48', '"quality_max": 48.0')
        flipped = {k: data[k] for k in reversed(TOP)}
        flipped["extra"] = "ignored"
        for path in (self.write(None, spelled), self.write(None, json.dumps(flipped, indent=4) + "\n\n"),
                     self.write(None, text, encoding="utf-8-sig"), self.write(None, json.dumps(data, separators=(",", ":")))):
            self.assertEqual(self.ok(path), base)


class Scale(Base):
    def test_200_files_of_30_runs(self):
        paths = [self.write(make_arm(f"task{i // 2:03d}", f"arm{i % 2}", 30, i)) for i in range(200)]
        start = time.monotonic()
        rows = parse_report(self.ok(*paths))[0]
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(len(rows), 200)


class BadInput(Base):
    def test_files_that_cannot_be_read(self):
        good = json.dumps(make_arm())
        dup_key = good.replace('"arm": "a"', '"arm": "a", "arm": "b"')
        for path in (str(self.dir / "missing.json"), str(self.dir), self.write(b""), self.write(b"\xff\xfe\x00"),
                     self.write(b"{"), self.write(b"[]"), self.write(b"null"), self.write(b"3"),
                     self.write(b"[" * 200000), self.write(None, dup_key), self.write(None, good + good)):
            with self.subTest(path=path):
                self.assertIn(Path(path).name, self.refused(path))

    def test_missing_fields_and_wrong_values(self):
        cases = []
        for key in TOP:
            data = make_arm()
            del data[key]
            cases.append((f"missing {key}", data))
        for key in RUN:
            data = make_arm()
            del data["runs"][1][key]
            cases.append((f"missing run {key}", data))
        for key in ("task", "arm", "model", "claude_code"):
            for value in ("", None, 3, "a\nb", "\ud800"):
                cases.append((f"{key}={value!r}", {**make_arm(), key: value}))
        cases += [(f"herd={v!r}", {**make_arm(), "herd": v}) for v in ("", 1, False)]
        cases += [(f"runs={v!r}", {**make_arm(), "runs": v}) for v in (None, {}, "x", [], [1, 2])]
        bad = {"run": ["", 1, None], "fully_correct": [0, 1, "true", None],
               "bad_inputs": [-1, 1.5, 2.0, True, "1"], "bad_inputs_max": [-1, 3.0, False, None]}
        for key in ("quality", "quality_max", "usd", "minutes"):
            bad[key] = [-1, "1", True, None, math.nan, math.inf, 10 ** 400]
        for key, values in bad.items():
            for value in values:
                data = make_arm()
                data["runs"][0][key] = value
                cases.append((f"run {key}={str(value)[:20]}", data))
        for name, data in cases:
            with self.subTest(name):
                self.refused(self.write(data))

    def test_unwritable_out_and_no_arguments(self):
        p = self.run_report(self.write(make_arm()), "--out", str(self.dir / "no" / "dir.md"))
        self.assertEqual((p.returncode, p.stdout, len(p.stderr.strip().split("\n"))), (2, "", 1), p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        p = self.run_report()
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("Traceback", p.stderr)


class Collision(Base):
    def test_contradictions_are_refused(self):
        one = make_arm(seed=1)
        self.refused(self.write(one), self.write(make_arm(seed=2)))
        self.refused(self.write(one), self.write(one))
        path = self.write(one)
        self.refused(path, path)
        twice = make_arm()
        twice["runs"][2]["run"] = twice["runs"][0]["run"]
        self.refused(self.write(twice))
        self.refused(self.write(make_arm(arm="x", qmax=48)), self.write(make_arm(arm="y", qmax=47)))
        mixed = make_arm()
        mixed["runs"][0].update(quality=1, quality_max=47)
        self.refused(self.write(mixed))

    def test_equal_but_distinct_entries_are_all_counted(self):
        a = make_arm("t1", "a", 4)
        a["runs"] = [{**a["runs"][0], "run": f"r{i}"} for i in range(4)]
        self.recount([a, {**copy.deepcopy(a), "arm": "b"}, {**copy.deepcopy(a), "task": "t2"},
                      make_arm("t3", "a", qmax=6)])


class OneBadPart(Base):
    def test_one_broken_file_or_run_refuses_everything(self):
        good = [self.write(make_arm(arm=a)) for a in "abc"]
        broken_run = make_arm(arm="z", n=5)
        broken_run["runs"][4]["quality"] = 49
        for bad in (str(self.dir / "gone.json"), self.write(b"{"), self.write(broken_run)):
            for paths in ([bad, *good], [*good, bad]):
                self.assertIn(Path(bad).name, self.refused(*paths))


def acceptable(data):
    """Simple restatement of the three named refusals and the other limits mutated below."""
    if any(k not in data for k in TOP) or not 2 <= len(data["runs"]) <= 30:
        return False
    runs = data["runs"]
    if any(k not in r for r in runs for k in RUN):
        return False
    return (all(0 <= r["quality"] <= r["quality_max"] and 0 <= r["bad_inputs"] <= r["bad_inputs_max"] for r in runs)
            and len({r["run"] for r in runs}) == len(runs) and len({r["quality_max"] for r in runs}) == 1)


class Refusal(Base):
    def test_random_mutations_match_a_separate_validator(self):
        seen = set()
        for seed in range(60):
            rng = random.Random(seed)
            data = make_arm(n=rng.choice([0, 1, 2, 2, 5, 29, 30, 31, 40]), seed=seed)
            if data["runs"] and rng.random() < 0.7:
                run = rng.choice(data["runs"])
                kind = rng.randrange(6)
                if kind == 0:
                    del run[rng.choice(RUN)]
                elif kind == 1:
                    run["quality"] = run["quality_max"] + rng.choice([0, 1e-9, 1])
                elif kind == 2:
                    run["bad_inputs"] = run["bad_inputs_max"] + rng.choice([0, 1])
                elif kind == 3:
                    run["run"] = data["runs"][0]["run"]
                elif kind == 4:
                    del data[rng.choice(TOP[:5])]
                else:
                    run["usd"] = run["minutes"] = 0
            want = acceptable(data)
            seen.add(want)
            with self.subTest(seed=seed):
                if want:
                    self.ok(self.write(data))
                else:
                    self.refused(self.write(data))
        self.assertEqual(seen, {True, False})


class Out(Base):
    def test_out_writes_the_same_report(self):
        paths = [self.write(make_arm("é", a)) for a in "ba"]
        text = self.ok(*paths)
        out = self.dir / "out.md"
        out.write_text("old content\n" * 100, encoding="utf-8")
        self.assertEqual(self.ok(*paths, "--out", str(out)), "")
        self.assertEqual(out.read_bytes().decode("utf-8"), text)


class Readme(unittest.TestCase):
    def test_readme(self):
        text = (HERE / "README.md").read_text(encoding="utf-8")
        for word in TOP + RUN:
            self.assertRegex(text, rf"\b{word}\b")
        self.assertRegex(text, r"python3 examples/suite/report\.py \S+\.json")
        for path in HERE.glob("*"):
            if path.suffix in (".md", ".py"):
                body = path.read_text(encoding="utf-8")
                self.assertFalse([c for c in body if c in "\u2013\u2014" or ord(c) >= 0x2190], path.name)


def refuse_demo(kind):
    """Run report.py on input it must refuse and pass its exit code and stderr through."""
    if not SCRIPT.is_file():
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp, "a.json"), Path(tmp, "b.json")
        a.write_text(json.dumps(make_arm(seed=1)), encoding="utf-8")
        if kind == "collision":
            b.write_text(json.dumps(make_arm(seed=2)), encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), str(a), str(b)], timeout=20).returncode


if __name__ == "__main__":
    if sys.argv[1:2] == ["refuse"]:
        sys.exit(refuse_demo(sys.argv[2]))
    unittest.main()
