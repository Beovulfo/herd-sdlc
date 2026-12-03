"""Tests for report_m6.py: the committed M6 data, the SUITE.md section, and the refusals.

Run from examples/suite: python3 -m unittest test_report_m6
The section test does not import report_m6: it reads the raw JSON files and recomputes every number.
"""
import contextlib
import importlib.util
import io
import json
import math
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "results" / "m6"
CONTROL = DATA / "control"
SCRIPT = HERE / "report_m6.py"
SUITE = HERE.parent / "SUITE.md"
SM_ARM = HERE.parent / "supermarket-route" / "suite" / "arms" / "arm-haiku-herd.json"
BUS_ARM = HERE.parent / "bus-transfer" / "arms" / "arm-haiku-herd.json"
BANNED = ("/Users/", "/private/", "/var/", "/home/", "talmagro")
SMALL = [f"ref{i}" for i in range(1, 7)] + [f"swe{i}" for i in range(1, 6)]
HARD = [f"swh{i}" for i in range(1, 8)]
TURNS = json.loads((CONTROL / "transcripts.json").read_text(encoding="utf-8"))["turns"]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_script(*args):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True,
                          encoding="utf-8")


def set_of(tk):
    if tk in ("sm", "bus"):
        return tk
    return "small" if tk in SMALL else "hard"


def fisher(k1, n1, k0, n0):
    big_k, big_n = k1 + k0, n1 + n0
    return sum(math.comb(big_k, i) * math.comb(big_n - big_k, n1 - i) for i in range(k1 + 1)) / math.comb(big_n, n1)


def sd(values):
    return statistics.stdev(values)


def pct(new, old):
    return 100.0 * (new - old) / old


def probe_bad(probe):
    cell = probe.rstrip().rstrip("|").split("|")[-1].strip()
    handled, total = cell.split(" of ")
    return int(handled), int(total)


def version_text(counts):
    items = sorted(counts.items(), key=lambda kv: tuple(int(x) for x in kv[0].split(".")))
    return items[0][0] if len(items) == 1 else ", ".join(f"{v} ({n})" for v, n in items)


def welch_t(a, b):
    """Welch t of a minus b, and its df. Written here, not imported from report_m6."""
    na, nb = len(a), len(b)
    ea, eb = statistics.variance(a) / na, statistics.variance(b) / nb
    t = (statistics.fmean(a) - statistics.fmean(b)) / math.sqrt(ea + eb)
    df = (ea + eb) ** 2 / (ea ** 2 / (na - 1) + eb ** 2 / (nb - 1))
    return t, df


def minutes_all(run):
    if run["name"] in TURNS:
        return sum(t["min"] for t in TURNS[run["name"]])
    return run["min"]


def edit(path, change):
    data = load(path)
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


class Recount:
    """Every number of the section, recomputed from the raw files with its own code."""

    def __init__(self):
        final = load(DATA / "final.json")["runs"]
        self.m6 = final
        self.scores = {p.stem: load(p) for p in (DATA / "scores").glob("*.json")}
        self.routes = load(DATA / "routes.json")
        small = load(DATA / "baseline-small.json")
        self.small_default, self.small_hd = small["default"], small["haiku_design"]
        self.arm_sm = load(HERE.parent / "supermarket-route" / "suite" / "arms" / "arm-haiku-herd.json")["runs"]
        self.arm_bus = load(HERE.parent / "bus-transfer" / "arms" / "arm-haiku-herd.json")["runs"]
        self.hard = [r for r in load(HERE.parent / "swe-verified" / "results" / "hard-0.18.1.json")
                     if r["arm"] == "herd"]
        self.claude = load(CONTROL / "transcripts.json")["claude_code"]

    def m6_of(self, s):
        return [r for r in self.m6 if set_of(r["tk"]) == s]

    def base_of(self, s):
        if s == "sm":
            return [{"ok": r["fully_correct"], "q": r["quality"], "bad": r["bad_inputs"],
                     "bt": r["bad_inputs_max"], "usd": r["usd"], "min": r["minutes"]} for r in self.arm_sm]
        if s == "bus":
            return [{"ok": r["fully_correct"], "q": r["quality"], "bad": r["bad_inputs"],
                     "bt": r["bad_inputs_max"], "usd": r["usd"], "min": r["minutes"]} for r in self.arm_bus]
        if s == "hard":
            return [{"ok": "resolved=yes" in r["result"], "usd": r["usd"], "min": r["min"],
                     "tk": r["name"].split("-")[0]} for r in self.hard]
        return [{"ok": row_ok(r["result"]), "usd": r["usd"], "min": r["min"], "tk": r["name"].split("-")[0]}
                for r in self.small_default]

    def table_row(self, label, herd, version, recs, live):
        n = len(recs)
        correct = f"{sum(r['ok'] for r in recs)} of {n}"
        if "q" in recs[0]:
            q = [r["q"] for r in recs]
            quality = f"{statistics.fmean(q):.2f} ({int(min(q))})"
            bad = f"{sum(r['bad'] for r in recs)} of {sum(r['bt'] for r in recs)}"
        else:
            quality, bad = "-", "-"
        usd = [r["usd"] for r in recs]
        mins = [r["min"] for r in recs]
        cost = f"{statistics.fmean(usd):.3f} ± {sd(usd):.3f}"
        minutes = f"{statistics.fmean(mins):.1f} ± {sd(mins):.1f}"
        if live:
            lv = [r["live_at_start"] for r in recs]
            live_cell = f"{statistics.fmean(lv):.1f} ({min(lv)} to {max(lv)})"
        else:
            live_cell = "-"
        return f"| {label} | {herd} | {version} | {n} | {correct} | {quality} | {bad} | {cost} | {minutes} | {live_cell} |"

    def m6_recs(self, s):
        out = []
        for r in self.m6_of(s):
            rec = {"ok": r["passed"], "usd": r["usd"], "min": r["min"], "live_at_start": r["live_at_start"]}
            if "quality" in r:
                handled, total = probe_bad(r["probe"])
                rec.update({"q": r["quality"], "bad": handled, "bt": total})
            out.append(rec)
        return out

    def changes(self):
        m6 = {s: [r["usd"] for r in self.m6_of(s)] for s in ("sm", "bus", "small", "hard")}
        base = {s: [r["usd"] for r in self.base_of(s)] for s in ("sm", "bus", "small", "hard")}
        m6_all = [u for s in m6 for u in m6[s]]
        base_all = [u for s in base for u in base[s]]
        run_w = pct(statistics.fmean(m6_all), statistics.fmean(base_all))
        m6_mean = {s: statistics.fmean(m6[s]) for s in m6}
        n_base = sum(len(base[s]) for s in base)
        mix = sum(len(base[s]) * m6_mean[s] for s in base) / n_base
        mix_change = pct(mix, statistics.fmean(base_all))
        equal = pct(statistics.fmean(m6_mean.values()),
                    statistics.fmean([statistics.fmean(base[s]) for s in base]))
        return run_w, mix_change, equal


class Data(unittest.TestCase):
    def test_final_and_scores_agree(self):
        final = load(DATA / "final.json")["runs"]
        self.assertEqual(len(final), 66)
        scores = {p.stem: load(p) for p in (DATA / "scores").glob("*.json")}
        self.assertEqual(sorted(scores), sorted(r["name"] for r in final))
        by_name = {r["name"]: r for r in final}
        for name, score in scores.items():
            for key, value in score.items():
                self.assertEqual(by_name[name][key], value, (name, key))
        self.assertTrue(all(n.startswith("m6g-") for n in scores))

    def test_routes_cover_every_run(self):
        routes = load(DATA / "routes.json")
        names = {r["name"] for r in load(DATA / "final.json")["runs"]}
        self.assertEqual(set(routes), names)
        for entry in routes.values():
            self.assertIn(entry["start"], ("fix", "standard"))
            self.assertIn(entry["end"], ("fix", "standard"))
        self.assertEqual(routes["m6g-swh4-r01"], {"start": "fix", "end": "standard"})

    def test_baseline_small_has_eleven_rows_each(self):
        small = load(DATA / "baseline-small.json")
        self.assertEqual(len(small["default"]), 11)
        self.assertEqual(len(small["haiku_design"]), 11)
        self.assertTrue(all("herd-venv" in r["name"] for r in small["default"]))

    def test_no_local_path_or_user_name(self):
        hits = []
        for path in DATA.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                hits += [f"{path.name}: {b}" for b in BANNED if b in text]
        self.assertEqual(hits, [])


class Section(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_script()
        cls.section = cls.result.stdout
        cls.suite = SUITE.read_text(encoding="utf-8")
        cls.r = Recount()

    def test_suite_contains_exactly_the_script_output(self):
        self.assertEqual(self.result.returncode, 0, self.result.stderr)
        self.assertIn(self.section, self.suite)
        self.assertTrue(self.section.startswith("## M6: Herd 0.19.0\n"))
        self.assertIn(self.section + "\n## What this says", self.suite)

    def test_intro(self):
        self.assertIn("115c828", self.section)
        self.assertIn("66 runs launched, 66 counted, 2026-12-03", self.section)
        self.assertIn("(suite/results/m6)", self.section)
        self.assertIn("(suite/report_m6.py)", self.section)

    def test_comparison_rows(self):
        r = self.r
        lines = self.section.splitlines()
        claude = r.claude
        expected = [
            r.table_row("supermarket-route", "0.18.1", version_text(claude["sm_018"]), r.base_of("sm"), False),
            r.table_row("supermarket-route", "0.19.0 (M6)", version_text(claude["sm_m6"]), r.m6_recs("sm"), True),
            r.table_row("bus-transfer", "0.18.1", version_text(claude["bus_018"]), r.base_of("bus"), False),
            r.table_row("bus-transfer", "0.19.0 (M6)", version_text(claude["bus_m6"]), r.m6_recs("bus"), True),
            r.table_row("11 small tasks", "0.18.1", version_text(claude["small_018"]), r.base_of("small"), False),
            r.table_row("11 small tasks", "0.19.0 (M6)", version_text(claude["small_m6"]), r.m6_recs("small"), True),
            r.table_row("11 small tasks", "0.18.1 (Haiku design)", version_text(claude["small_018_hd"]),
                        [{"ok": row_ok(x["result"]), "usd": x["usd"], "min": x["min"]}
                         for x in r.small_hd], False),
            r.table_row("7 hard tasks", "0.18.1", version_text(claude["hard_018"]), r.base_of("hard"), False),
            r.table_row("7 hard tasks", "0.19.0 (M6)", version_text(claude["hard_m6"]), r.m6_recs("hard"), True),
        ]
        for row in expected:
            self.assertIn(row, lines)
        self.assertIn("| supermarket-route | 0.19.0 (M6) | 2.1.335 | 6 | 5 of 6 | 46.83 (41) | 35 of 36 | 0.601 ± 0.163 | 13.2 ± 4.9 | 3.5 (1 to 6) |",
                      lines)
        self.assertIn("| 7 hard tasks | 0.19.0 (M6) | 2.1.335 | 21 | 17 of 21 | - | - | 0.061 ± 0.014 | 5.6 ± 1.5 | 3.4 (1 to 5) |",
                      lines)
        self.assertIn("| bus-transfer | 0.18.1 | 2.1.332 (3), 2.1.333 (7) | 10 | 10 of 10 | 48.00 (48) | 60 of 60 | 0.539 ± 0.156 | 9.9 ± 2.1 | - |",
                      lines)

    def test_routes_table(self):
        lines = self.section.splitlines()
        rows = {}
        for s, label in (("sm", "supermarket-route"), ("bus", "bus-transfer"), ("small", "11 small tasks"),
                         ("hard", "7 hard tasks")):
            rs = self.r.m6_of(s)
            routes = [self.r.routes[x["name"]] for x in rs]
            std = sum(1 for x in routes if x["start"] == "standard")
            fix = sum(1 for x in routes if x["start"] == "fix" and x["end"] == "fix")
            conv = [x["name"] for x in rs if self.r.routes[x["name"]]["start"] == "fix"
                    and self.r.routes[x["name"]]["end"] == "standard"]
            rows[label] = f"| {label} | {len(rs)} | {std} | {fix} | {', '.join(conv) or '-'} |"
        for row in rows.values():
            self.assertIn(row, lines)
        self.assertIn("| 7 hard tasks | 21 | 0 | 20 | m6g-swh4-r01 |", lines)

    def test_right_to_wrong_runs(self):
        lines = self.section.splitlines()
        self.assertIn("- m6g-sm-r02 (quality 41 of 48, route standard)", lines)
        self.assertIn("- m6g-ref4-r03 (route fix)", lines)
        self.assertIn("- m6g-swh4-r03 (route fix)", lines)
        self.assertEqual(sum(1 for x in lines if x.startswith("- m6g-")), 3)
        self.assertIn("Converted from the fix route to the standard route: m6g-swh4-r01 (passed).", lines)
        m6 = {r["name"]: r for r in self.r.m6}
        self.assertTrue(m6["m6g-swh4-r01"]["passed"])
        self.assertFalse(m6["m6g-swh4-r03"]["passed"])
        self.assertFalse(m6["m6g-ref4-r03"]["passed"])
        self.assertFalse(m6["m6g-sm-r02"]["passed"])
        self.assertEqual(self.r.routes["m6g-sm-r02"]["start"], "standard")
        self.assertEqual(self.r.routes["m6g-ref4-r03"]["start"], "fix")

    def test_quality_bar(self):
        r = self.r
        lines = self.section.splitlines()
        sm, bus = r.base_of("sm"), r.base_of("bus")
        sm_m6, bus_m6 = r.m6_of("sm"), r.m6_of("bus")
        p = {}
        p["sm_c"] = fisher(sum(x["passed"] for x in sm_m6), len(sm_m6), sum(x["ok"] for x in sm), len(sm))
        p["sm_b"] = fisher(sum(probe_bad(x["probe"])[0] for x in sm_m6), sum(probe_bad(x["probe"])[1] for x in sm_m6),
                           sum(x["bad"] for x in sm), sum(x["bt"] for x in sm))
        p["bus_c"] = fisher(sum(x["passed"] for x in bus_m6), len(bus_m6), sum(x["ok"] for x in bus), len(bus))
        p["bus_b"] = fisher(sum(probe_bad(x["probe"])[0] for x in bus_m6), sum(probe_bad(x["probe"])[1] for x in bus_m6),
                            sum(x["bad"] for x in bus), sum(x["bt"] for x in bus))
        small = r.base_of("small")
        p["small_c"] = fisher(sum(x["passed"] for x in r.m6_of("small")), len(r.m6_of("small")),
                              sum(x["ok"] for x in small), len(small))
        hard = r.base_of("hard")
        p["hard_c"] = fisher(sum(x["passed"] for x in r.m6_of("hard")), len(r.m6_of("hard")),
                             sum(x["ok"] for x in hard), len(hard))
        self.assertEqual(f"{p['sm_c']:.4f}", "0.3750")
        self.assertEqual(f"{p['sm_b']:.4f}", "0.3750")
        self.assertIn(f"| supermarket-route | {p['sm_c']:.4f} | {p['sm_b']:.4f} | PASS |", lines)
        self.assertIn(f"| bus-transfer | {p['bus_c']:.4f} | {p['bus_b']:.4f} | PASS |", lines)
        self.assertIn(f"| 11 small tasks | {p['small_c']:.4f} | - | PASS |", lines)
        self.assertIn(f"| 7 hard tasks | {p['hard_c']:.4f} | - | PASS |", lines)
        self.assertTrue(all(v >= 0.05 for v in p.values()))

    def test_cost_bar(self):
        run_w, mix, equal = self.r.changes()
        self.assertEqual(f"{run_w:.1f}", "-54.5")
        self.assertEqual(f"{equal:.1f}", "-10.4")
        # Unrounded inputs give -21.349. The release request quoted -21.4: the rounded 0.18.1 mean gives it.
        self.assertEqual(f"{mix:.1f}", "-21.3")
        self.assertAlmostEqual(mix, -21.349, places=3)
        base = {k: [x["usd"] for x in self.r.base_of(k)] for k in ("sm", "bus", "small", "hard")}
        n = sum(len(v) for v in base.values())
        new = sum(len(base[k]) * statistics.fmean([x["usd"] for x in self.r.m6_of(k)]) for k in base) / n
        old = round(sum(sum(v) for v in base.values()) / n, 4)
        self.assertEqual((old, f"{pct(new, old):.1f}"), (0.3576, "-21.4"))
        self.assertIn("Dividing by the 0.18.1 mean rounded to $0.3576 gives -21.4 percent.", self.section)
        lines = self.section.splitlines()
        self.assertIn("| run-weighted | -54.5 percent | at least 20 percent lower | PASS |", lines)
        self.assertIn(f"| same task mix as 0.18.1 | {mix:.1f} percent | at least 20 percent lower | PASS |", lines)
        self.assertIn("| equal weight per task set | -10.4 percent | at least 20 percent lower | FAIL |", lines)
        self.assertIn("Run-weighted is the bar as planned in issue 244.", self.section)

    def test_standard_route_sentence_is_replaced(self):
        self.assertNotIn("wrote its own reference solution", self.section)
        sm_change = pct(statistics.fmean([x["usd"] for x in self.r.m6_of("sm")]),
                        statistics.fmean([x["usd"] for x in self.r.base_of("sm")]))
        bus_change = pct(statistics.fmean([x["usd"] for x in self.r.m6_of("bus")]),
                         statistics.fmean([x["usd"] for x in self.r.base_of("bus")]))
        self.assertEqual((round(sm_change), round(bus_change)), (17, 25))
        self.assertIn("On the standard route cost rose by 17 percent on supermarket-route and 25 percent on "
                      "bus-transfer against the recorded 0.18.1 rows. The control below runs both Herd versions "
                      "on Claude Code 2.1.335, and the rise comes with the Claude Code version, not with Herd 0.19.0: "
                      "the 0.18.1 re-run cost $0.567 and $0.834 per run against $0.601 and $0.673 for 0.19.0 "
                      "(Welch t -0.36 and 0.98, not significant).", self.section)

    def test_reformatted_copy_gives_the_same_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "m6"
            shutil.copytree(DATA, dst)
            for path in [dst / "final.json", dst / "routes.json", dst / "baseline-small.json",
                         *(dst / "scores").glob("*.json")]:
                path.write_text(json.dumps(load(path), indent=4) + "\n", encoding="utf-8")
            result = run_script(str(dst))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, self.section)

    def test_cost_mode_on_final_json(self):
        result = run_script("--cost", str(DATA / "final.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "run-weighted: -54.5 percent\n"
                                        "same task mix as 0.18.1: -21.3 percent\n"
                                        "equal weight per task set: -10.4 percent\n")


def row_ok(result):
    if "resolved=" in result:
        return "resolved=yes" in result
    return "structure=pass" in result and "behaviour=pass" in result


class Refusals(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dst = Path(self.tmp.name) / "m6"
        shutil.copytree(DATA, self.dst)

    def tearDown(self):
        self.tmp.cleanup()

    def edit(self, rel, change):
        path = self.dst / rel
        data = load(path)
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def final_run(self, data, name):
        return next(r for r in data["runs"] if r["name"] == name)

    def assert_refused(self, args, out=None):
        before = out.read_bytes() if out and out.exists() else None
        result = run_script(*args, *(["--out", str(out)] if out else []))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.count("\n"), 1, result.stderr)
        self.assertTrue(result.stderr.startswith("report_m6.py: "), result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if out is None:
            return
        if before is None:
            self.assertFalse(out.exists())
        else:
            self.assertEqual(out.read_bytes(), before)

    def test_missing_final_json(self):
        (self.dst / "final.json").unlink()
        self.assert_refused([str(self.dst)])

    def test_missing_scores_folder(self):
        shutil.rmtree(self.dst / "scores")
        self.assert_refused([str(self.dst)])

    def test_missing_data_folder(self):
        self.assert_refused([str(self.dst / "nope")])

    def test_invalid_json(self):
        (self.dst / "final.json").write_text("{", encoding="utf-8")
        self.assert_refused([str(self.dst)])

    def test_not_utf8(self):
        (self.dst / "routes.json").write_bytes(b"\xff\xfe{}")
        self.assert_refused([str(self.dst)])

    def test_wrong_top_level_type(self):
        (self.dst / "final.json").write_text("[]", encoding="utf-8")
        self.assert_refused([str(self.dst)])

    def test_missing_field(self):
        self.edit("final.json", lambda d: self.final_run(d, "m6g-bus-r02").pop("usd"))
        self.assert_refused([str(self.dst)])

    def test_unknown_tk(self):
        self.edit("final.json", lambda d: self.final_run(d, "m6g-sm-r01").update(tk="xyz"))
        self.assert_refused([str(self.dst)])

    def test_empty_runs(self):
        self.edit("final.json", lambda d: d.update(runs=[]))
        self.assert_refused([str(self.dst)])

    def test_task_set_with_no_run(self):
        self.edit("final.json", lambda d: d.update(runs=[r for r in d["runs"] if r["tk"] != "sm"]))
        for path in (self.dst / "scores").glob("m6g-sm-*.json"):
            path.unlink()
        self.assert_refused([str(self.dst)])

    def test_usd_not_a_finite_number(self):
        for i, bad in enumerate((-1, "0.5", True, float("nan"), 1e400)):
            with self.subTest(bad=bad):
                tmp = Path(self.tmp.name) / f"case-{i}"
                shutil.copytree(DATA, tmp)
                data = load(tmp / "final.json")
                self.final_run(data, "m6g-ref1-r01")["usd"] = bad
                text = json.dumps(data, allow_nan=True)
                (tmp / "final.json").write_text(text, encoding="utf-8")
                score = load(tmp / "scores" / "m6g-ref1-r01.json")
                score["usd"] = bad
                (tmp / "scores" / "m6g-ref1-r01.json").write_text(json.dumps(score, allow_nan=True),
                                                                  encoding="utf-8")
                result = run_script(str(tmp))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)

    def test_repeated_run_name_in_cost_list(self):
        cost = Path(self.tmp.name) / "cost.json"
        runs = [{"name": "a", "tk": "sm", "usd": 1}, {"name": "a", "tk": "bus", "usd": 1}]
        cost.write_text(json.dumps({"runs": runs}), encoding="utf-8")
        self.assert_refused(["--cost", str(cost)])

    def test_cost_list_refusals(self):
        cases = {
            "empty": {"runs": []},
            "unknown tk": {"runs": [{"name": "a", "tk": "zzz", "usd": 1}]},
            "missing usd": {"runs": [{"name": "a", "tk": "sm"}]},
            "usd bool": {"runs": [{"name": "a", "tk": "sm", "usd": True}]},
            "missing set": {"runs": [{"name": "a", "tk": "sm", "usd": 1}]},
        }
        for label, body in cases.items():
            with self.subTest(label=label):
                cost = Path(self.tmp.name) / "cost-case.json"
                cost.write_text(json.dumps(body), encoding="utf-8")
                self.assert_refused(["--cost", str(cost)])

    def test_repeated_name_across_score_files(self):
        shutil.copy(self.dst / "scores" / "m6g-sm-r01.json", self.dst / "scores" / "m6g-sm-r99.json")
        self.assert_refused([str(self.dst)])

    def test_score_disagrees_with_final(self):
        self.edit("scores/m6g-bus-r03.json", lambda d: d.update(usd=0.001))
        self.assert_refused([str(self.dst)])

    def test_run_without_score_file(self):
        (self.dst / "scores" / "m6g-swh4-r03.json").unlink()
        self.assert_refused([str(self.dst)])

    def test_score_file_without_run(self):
        self.edit("scores/m6g-sm-r01.json", lambda d: d.update(name="m6g-sm-r99"))
        (self.dst / "scores" / "m6g-sm-r01.json").rename(self.dst / "scores" / "m6g-sm-r99.json")
        self.assert_refused([str(self.dst)])

    def test_run_without_route(self):
        self.edit("routes.json", lambda d: d.pop("m6g-ref2-r02"))
        self.assert_refused([str(self.dst)])

    def test_quality_over_quality_max(self):
        def over(d):
            self.final_run(d, "m6g-sm-r03")["quality"] = 49
        self.edit("final.json", over)
        self.edit("scores/m6g-sm-r03.json", lambda d: d.update(quality=49))
        self.assert_refused([str(self.dst)])

    def test_absolute_local_path_in_a_data_file(self):
        self.edit("final.json", lambda d: d.update(herd="/Users/someone/herd"))
        self.assert_refused([str(self.dst)])

    def test_out_file_is_not_written_on_refusal(self):
        out = Path(self.tmp.name) / "section.md"
        (self.dst / "routes.json").unlink()
        self.assert_refused([str(self.dst)], out=out)
        out.write_text("keep me", encoding="utf-8")
        self.assert_refused([str(self.dst)], out=out)

    def test_out_file_written_when_valid(self):
        out = Path(self.tmp.name) / "section.md"
        result = run_script("--out", str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(out.read_text(encoding="utf-8"), run_script().stdout)


class Control(unittest.TestCase):
    """Every control cell, Welch t and version cell, recomputed from the raw JSON with this file's own code."""

    @classmethod
    def setUpClass(cls):
        cls.result = run_script()
        cls.out = cls.result.stdout
        cls.section = cls.out.split("### Control: same Claude Code")[-1]
        cls.control = load(CONTROL / "control.json")["tasks"]
        cls.scores = {p.stem: load(p) for p in (CONTROL / "scores").glob("*.json")}
        cls.scores.update({p.stem: load(p) for p in (DATA / "scores").glob("m6g-*.json")})
        cls.claude = load(CONTROL / "transcripts.json")["claude_code"]
        cls.final = load(DATA / "final.json")["runs"]
        cls.arm = {"sm": load(SM_ARM)["runs"], "bus": load(BUS_ARM)["runs"]}
        cls.names = {"sm": "supermarket-route", "bus": "bus-transfer"}

    def runs(self, tk, arm):
        return self.control[tk][arm]["runs"]

    def cell_row(self, label, herd, version, runs):
        n = len(runs)
        q = [r["quality"] for r in runs]
        usd = [r["usd"] for r in runs]
        mins = [r["min"] for r in runs]
        alls = [minutes_all(r) for r in runs]
        bad = sum(r["bad_inputs"] for r in runs)
        total = sum(probe_bad(self.scores[r["name"]]["probe"])[1] for r in runs)
        long = sum(1 for r in runs if r["sonnet_out"] > 30000)
        return (f"| {label} | {herd} | {version} | {n} | {sum(r['passed'] for r in runs)} of {n} | "
                f"{statistics.fmean(q):.2f} ({int(min(q))}) | {bad} of {total} | "
                f"{statistics.fmean(usd):.3f} ± {statistics.stdev(usd):.3f} | "
                f"{statistics.fmean(mins):.1f} ± {statistics.stdev(mins):.1f} | "
                f"{statistics.fmean(alls):.1f} ± {statistics.stdev(alls):.1f} | {long} of {n} |")

    def test_script_runs_clean(self):
        self.assertEqual(self.result.returncode, 0, self.result.stderr)
        self.assertEqual(self.result.stderr, "")
        self.assertIn("### Control: same Claude Code", self.out)

    def test_rows_recomputed(self):
        v = {row: version_text(self.claude[row]) for row in self.claude}
        lines = self.section.splitlines()
        expected = [
            self.cell_row("supermarket-route", "0.18.1 (re-run)", v["sm_control"], self.runs("sm", "m6c")),
            self.cell_row("supermarket-route", "0.19.0 (M6)", v["sm_m6"], self.runs("sm", "m6g")),
            self.cell_row("bus-transfer", "0.18.1 (re-run)", v["bus_control"], self.runs("bus", "m6c")),
            self.cell_row("bus-transfer", "0.19.0 (M6)", v["bus_m6"], self.runs("bus", "m6g")),
        ]
        for row in expected:
            self.assertIn(row, lines)
        self.assertEqual(v["sm_control"], "2.1.335")
        self.assertEqual(v["bus_control"], "2.1.335")

    def test_welch_rows_and_stored_t(self):
        lines = self.section.splitlines()
        for tk in ("sm", "bus"):
            c, g = self.runs(tk, "m6c"), self.runs(tk, "m6g")
            t, df = welch_t([r["usd"] for r in c], [r["usd"] for r in g])
            tm, dfm = welch_t([minutes_all(r) for r in c], [minutes_all(r) for r in g])
            self.assertAlmostEqual(t, self.control[tk]["welch_usd_c_vs_g"]["t"], delta=0.0006)
            self.assertIn(f"| {self.names[tk]} | {t:.2f} ({df:.1f}) | {tm:.2f} ({dfm:.1f}) |", lines)

    def test_rerun_against_recorded_is_within_noise(self):
        t = {}
        for tk in ("sm", "bus"):
            t[tk], _ = welch_t([r["usd"] for r in self.runs(tk, "m6c")], [r["usd"] for r in self.arm[tk]])
            self.assertLess(abs(t[tk]), 1.96)
        self.assertIn(f"Welch t {t['sm']:.2f} on supermarket-route and {t['bus']:.2f} on bus-transfer, $ per run",
                      self.section)

    def test_sentence_numbers(self):
        m6 = {tk: [r["usd"] for r in self.final if r["tk"] == tk] for tk in ("sm", "bus")}
        base = {tk: [r["usd"] for r in self.arm[tk]] for tk in ("sm", "bus")}
        c = {tk: statistics.fmean([r["usd"] for r in self.runs(tk, "m6c")]) for tk in ("sm", "bus")}
        g = {tk: statistics.fmean([r["usd"] for r in self.runs(tk, "m6g")]) for tk in ("sm", "bus")}
        t = {tk: welch_t([r["usd"] for r in self.runs(tk, "m6c")], [r["usd"] for r in self.runs(tk, "m6g")])[0]
             for tk in ("sm", "bus")}
        sm_change = pct(statistics.fmean(m6["sm"]), statistics.fmean(base["sm"]))
        bus_change = pct(statistics.fmean(m6["bus"]), statistics.fmean(base["bus"]))
        sentence = (f"On the standard route cost rose by {sm_change:.0f} percent on supermarket-route and "
                    f"{bus_change:.0f} percent on bus-transfer against the recorded 0.18.1 rows. The control below "
                    f"runs both Herd versions on Claude Code {version_text(self.claude['sm_m6'])}, and the rise comes with "
                    f"the Claude Code version, not with Herd 0.19.0: the 0.18.1 re-run cost ${c['sm']:.3f} and "
                    f"${c['bus']:.3f} per run against ${g['sm']:.3f} and ${g['bus']:.3f} for 0.19.0 "
                    f"(Welch t {t['sm']:.2f} and {t['bus']:.2f}, not significant).")
        self.assertIn(sentence, self.out)
        self.assertLess(max(abs(x) for x in t.values()), 1.96)

    def test_turn_notes_and_limits(self):
        for name in ("m6c-sm-r04", "m6c-bus-r05"):
            a, b = TURNS[name][0]["min"], TURNS[name][1]["min"]
            self.assertIn(f"{name} had 2 turns of {a:.1f}, {b:.1f} min", self.section)
        self.assertIn("All turns is the sum of the turn durations, not wall clock.", self.section)
        self.assertIn("six runs per cell", self.section)
        self.assertIn("The supermarket-route arm file says 2.1.332, but its ten transcripts report 2.1.333.",
                      self.section)


class ControlRefusals(unittest.TestCase):
    """Refusals on copies of the data: exit 2, one stderr line, no stdout, --out untouched."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.count = 0

    def tearDown(self):
        self.tmp.cleanup()

    def copy_with(self, mutate):
        self.count += 1
        dst = Path(self.tmp.name) / f"case{self.count}" / "m6"
        shutil.copytree(DATA, dst)
        mutate(dst)
        return dst

    def run_report(self, dst, out):
        """The same main() the command runs, in-process, with --out so that nothing reaches stdout."""
        spec = importlib.util.spec_from_file_location("report_m6_tests", SCRIPT)
        report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = report.main([str(dst), "--out", str(out)])
        return code, err.getvalue()

    def assert_refused(self, mutate, out=None):
        dst = self.copy_with(mutate)
        out = out or Path(self.tmp.name) / "section.md"
        before = out.read_bytes() if out.exists() else None
        code, err = self.run_report(dst, out)
        self.assertEqual(code, 2, err)
        self.assertEqual(err.count("\n"), 1, err)
        self.assertTrue(err.startswith("report_m6.py: "), err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(out.read_bytes() if out.exists() else None, before)

    def control_json(self, change):
        return lambda d: edit(d / "control" / "control.json", change)

    def transcripts(self, change):
        return lambda d: edit(d / "control" / "transcripts.json", change)

    def score(self, name, change):
        return lambda d: edit(d / "control" / "scores" / f"{name}.json", change)

    def test_bad_input_files(self):
        def write(rel, text):
            return lambda d: (d / "control" / rel).write_text(text, encoding="utf-8")

        cases = {
            "folder missing": lambda d: shutil.rmtree(d / "control"),
            "control.json missing": lambda d: (d / "control" / "control.json").unlink(),
            "transcripts.json missing": lambda d: (d / "control" / "transcripts.json").unlink(),
            "scores folder missing": lambda d: shutil.rmtree(d / "control" / "scores"),
            "control.json not UTF-8": lambda d: (d / "control" / "control.json").write_bytes(b"\xff\xfe{}"),
            "transcripts.json bad JSON": write("transcripts.json", "{"),
            "control.json wrong type": write("control.json", "[]"),
            "absolute local path": self.transcripts(lambda x: x.update(note="/Users/someone/herd")),
            "repeated key": write("control.json", '{"tasks": 1, "tasks": 2}'),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                self.assert_refused(mutate)

    def test_bad_input_control_runs(self):
        def run(tk, arm, index=0):
            return lambda x: x["tasks"][tk][arm]["runs"][index]

        cases = {
            "task missing": self.control_json(lambda x: x["tasks"].pop("bus")),
            "arm missing": self.control_json(lambda x: x["tasks"]["sm"].pop("m6g")),
            "empty runs": self.control_json(lambda x: x["tasks"]["sm"]["m6c"].update(runs=[])),
            "run missing usd": self.control_json(lambda x: run("sm", "m6c")(x).pop("usd")),
            "run passed not true or false": self.control_json(
                lambda x: run("bus", "m6g")(x).update(passed="yes")),
            "run named for another task": self.control_json(
                lambda x: run("bus", "m6g")(x).update(name="m6g-sm-r01")),
            "run name without rNN": self.control_json(lambda x: run("bus", "m6g")(x).update(name="m6g-bus-1")),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                self.assert_refused(mutate)

    def test_bad_input_versions_and_turns(self):
        cases = {
            "row missing": self.transcripts(lambda x: x["claude_code"].pop("hard_018")),
            "row empty": self.transcripts(lambda x: x["claude_code"].update(bus_m6={})),
            "version not N.N.N": self.transcripts(lambda x: x["claude_code"].update(sm_m6={"2.1": 6})),
            "count not an integer": self.transcripts(lambda x: x["claude_code"].update(sm_m6={"2.1.335": "6"})),
            "count zero": self.transcripts(lambda x: x["claude_code"].update(sm_m6={"2.1.335": 0})),
            "counts not summing to the runs": self.transcripts(
                lambda x: x["claude_code"].update(sm_018={"2.1.333": 9})),
            "control row with two versions": self.transcripts(
                lambda x: x["claude_code"].update(sm_control={"2.1.335": 3, "2.1.333": 3})),
            "control row on another version": self.transcripts(
                lambda x: x["claude_code"].update(bus_control={"2.1.333": 6})),
            "unknown row": self.transcripts(lambda x: x["claude_code"].update(extra={"2.1.335": 1})),
            "turns for a run not in control.json": self.transcripts(
                lambda x: x["turns"].update({"m6c-sm-r99": x["turns"]["m6c-sm-r04"]})),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                self.assert_refused(mutate)

    def test_collision_between_files(self):
        def duplicate(x):
            runs = x["tasks"]["sm"]["m6c"]["runs"]
            runs.append(dict(runs[0]))

        def m6g_run(x, tk, index, key, value):
            x["tasks"][tk]["m6g"]["runs"][index][key] = value

        cases = {
            "repeated run name": self.control_json(duplicate),
            "score name differs from file name": self.score("m6c-sm-r01", lambda x: x.update(name="m6c-sm-r02")),
            "m6c score passed differs": self.score("m6c-sm-r03", lambda x: x.update(passed=True)),
            "m6c score quality differs": self.score("m6c-sm-r01", lambda x: x.update(quality=47)),
            "m6c score bad_inputs differs": self.score("m6c-sm-r01", lambda x: x.update(bad_inputs=5)),
            "m6c score usd differs": self.score("m6c-sm-r01", lambda x: x.update(usd=0.54)),
            "m6c score min differs": self.score("m6c-sm-r01", lambda x: x.update(min=9.6)),
            "zero usd and min with a result subtype": self.score(
                "m6c-sm-r01", lambda x: x.update(usd=0, min=0.0, subtype="success")),
            "zero usd and min without a turns entry": self.transcripts(lambda x: x["turns"].pop("m6c-bus-r05")),
            "m6g passed differs from final.json": self.control_json(lambda x: x["tasks"]["sm"]["m6g"]["runs"][1]
                                                                    .update(passed=True)),
            "m6g quality differs from final.json": self.control_json(lambda x: x["tasks"]["sm"]["m6g"]["runs"][0]
                                                                     .update(quality=47)),
            "m6g bad_inputs differs from final.json": self.control_json(lambda x: x["tasks"]["bus"]["m6g"]["runs"][0]
                                                                        .update(bad_inputs=4)),
            "m6g usd differs from final.json": self.control_json(lambda x: x["tasks"]["sm"]["m6g"]["runs"][2]
                                                                 .update(usd=0.4000)),
            "m6g set of names differs from final.json": self.control_json(
                lambda x: x["tasks"]["sm"]["m6g"]["runs"].pop()),
            "last turn usd differs from its run": self.transcripts(
                lambda x: x["turns"]["m6c-sm-r04"][1].update(usd=0.5)),
            "last turn min differs from its run": self.transcripts(
                lambda x: x["turns"]["m6c-bus-r05"][1].update(min=1.0)),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                self.assert_refused(mutate)

    def test_one_bad_part_fails_the_whole_report(self):
        def copy_score(src, dst_name):
            def mutate(d):
                scores = d / "control" / "scores"
                shutil.copy(scores / f"{src}.json", scores / f"{dst_name}.json")
                edit(scores / f"{dst_name}.json", lambda x: x.update(name=dst_name))
            return mutate

        def rename_score(d):
            scores = d / "control" / "scores"
            (scores / "m6c-sm-r02.json").rename(scores / "m6c-sm-r77.json")

        cases = {
            "one m6c run without a score file": lambda d: (d / "control" / "scores" / "m6c-sm-r03.json").unlink(),
            "one score file without an m6c run": copy_score("m6c-sm-r01", "m6c-sm-r99"),
            "one score file named for another run": rename_score,
            "one bad version entry": self.transcripts(lambda x: x["claude_code"].update(
                bus_018={"2.1.332": 3, "v2.1.33": 7})),
            "one turns entry with a single turn": self.transcripts(
                lambda x: x["turns"].update({"m6c-sm-r04": x["turns"]["m6c-sm-r04"][:1]})),
            "one negative usd among six runs": self.control_json(
                lambda x: x["tasks"]["sm"]["m6c"]["runs"][5].update(usd=-1)),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                self.assert_refused(mutate)

    def test_refusal_stale_aggregate(self):
        cases = {
            "n": self.control_json(lambda x: x["tasks"]["sm"]["m6c"].update(n=5)),
            "correct": self.control_json(lambda x: x["tasks"]["sm"]["m6c"].update(correct=6)),
            "long": self.control_json(lambda x: x["tasks"]["sm"]["m6c"].update(long=0)),
            "usd_mean": self.control_json(lambda x: x["tasks"]["bus"]["m6g"].update(usd_mean=0.6)),
            "welch usd t": self.control_json(lambda x: x["tasks"]["bus"]["welch_usd_c_vs_g"].update(t=0.5)),
            "long flag against sonnet_out": self.control_json(
                lambda x: x["tasks"]["sm"]["m6c"]["runs"][0].update(long=True)),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                self.assert_refused(mutate)
        out = Path(self.tmp.name) / "section.md"
        out.write_text("keep me", encoding="utf-8")
        self.assert_refused(cases["n"], out=out)
        self.assertEqual(out.read_text(encoding="utf-8"), "keep me")
        self.assert_refused(cases["welch usd t"], out=out)
        self.assertEqual(out.read_text(encoding="utf-8"), "keep me")

    def test_refusal_welch_needs_two_runs_and_variance(self):
        def set_runs(tk, runs, usd_mean):
            def change(x):
                node = x["tasks"][tk]["m6c"]
                node.update(runs=runs, n=len(runs), correct=sum(r["passed"] for r in runs),
                            long=sum(r["long"] for r in runs), usd_mean=usd_mean)
            return self.control_json(change)

        base = load(CONTROL / "control.json")["tasks"]["bus"]["m6c"]["runs"]
        cases = {
            "one run in an arm": set_runs("bus", base[:1], base[0]["usd"]),
            "zero variance in an arm": set_runs("sm", [dict(r, usd=0.5) for r in
                                                       load(CONTROL / "control.json")["tasks"]["sm"]["m6c"]["runs"]],
                                                0.5),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                self.assert_refused(mutate)

    def test_refusal_welch_t_decides(self):
        rng = random.Random(20261203)
        outcomes = {"served": 0, "refused": 0}
        for trial in range(8):
            factors = {}
            for tk in ("sm", "bus"):
                for arm in ("m6c", "m6g"):
                    scale = rng.uniform(0.7, 1.4)
                    for r in load(CONTROL / "control.json")["tasks"][tk][arm]["runs"]:
                        factors[r["name"]] = scale * rng.uniform(0.9, 1.1)
            dst = self.copy_with(lambda d, f=factors: perturb(d, f))
            control = load(dst / "control" / "control.json")["tasks"]
            ts = [welch_t([r["usd"] for r in control[tk]["m6c"]["runs"]],
                          [r["usd"] for r in control[tk]["m6g"]["runs"]])[0] for tk in ("sm", "bus")]
            out = Path(self.tmp.name) / f"section{trial}.md"
            code, err = self.run_report(dst, out)
            if max(abs(t) for t in ts) >= 1.96:
                outcomes["refused"] += 1
                self.assertEqual(code, 2, err)
                self.assertEqual(err.count("\n"), 1, err)
                self.assertIn("Welch", err)
                self.assertFalse(out.exists())
            else:
                outcomes["served"] += 1
                self.assertEqual(code, 0, err)
                self.assertIn("### Control: same Claude Code", out.read_text(encoding="utf-8"))
        self.assertTrue(all(outcomes.values()), outcomes)


def perturb(d, factors):
    """Scale every control run's usd, keeping the copies consistent: scores, final.json, turns and aggregates."""
    control_dir = d / "control"
    data = load(control_dir / "control.json")
    final_path, transcripts_path = d / "final.json", control_dir / "transcripts.json"
    final = load(final_path)
    transcripts = load(transcripts_path)
    for tk in ("sm", "bus"):
        for arm in ("m6c", "m6g"):
            node = data["tasks"][tk][arm]
            for r in node["runs"]:
                v = r["usd"] * factors[r["name"]]
                r["usd"] = v
                if arm == "m6c":
                    path = control_dir / "scores" / f"{r['name']}.json"
                    score = load(path)
                    if score["usd"] != 0:
                        score["usd"] = round(v, 2)
                        path.write_text(json.dumps(score), encoding="utf-8")
                else:
                    for fr in final["runs"]:
                        if fr["name"] == r["name"]:
                            fr["usd"] = round(v, 3)
                    path = d / "scores" / f"{r['name']}.json"
                    score = load(path)
                    score["usd"] = round(v, 3)
                    path.write_text(json.dumps(score), encoding="utf-8")
                if r["name"] in transcripts["turns"]:
                    transcripts["turns"][r["name"]][-1]["usd"] = v
            node["usd_mean"] = statistics.fmean([r["usd"] for r in node["runs"]])
        ts = welch_t([r["usd"] for r in data["tasks"][tk]["m6c"]["runs"]],
                     [r["usd"] for r in data["tasks"][tk]["m6g"]["runs"]])[0]
        data["tasks"][tk]["welch_usd_c_vs_g"]["t"] = round(ts, 3)
    final_path.write_text(json.dumps(final), encoding="utf-8")
    (control_dir / "control.json").write_text(json.dumps(data), encoding="utf-8")
    transcripts_path.write_text(json.dumps(transcripts), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
