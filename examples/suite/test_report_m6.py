"""Tests for report_m6.py: the committed M6 data, the SUITE.md section, and the refusals.

Run from examples/suite: python3 -m unittest test_report_m6
The section test does not import report_m6: it reads the raw JSON files and recomputes every number.
"""
import json
import math
import shutil
import statistics
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "results" / "m6"
SCRIPT = HERE / "report_m6.py"
SUITE = HERE.parent / "SUITE.md"
BANNED = ("/Users/", "/private/", "/var/", "/home/", "talmagro")
SMALL = [f"ref{i}" for i in range(1, 7)] + [f"swe{i}" for i in range(1, 6)]
HARD = [f"swh{i}" for i in range(1, 8)]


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

    def table_row(self, label, herd, recs, live):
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
        return f"| {label} | {herd} | {n} | {correct} | {quality} | {bad} | {cost} | {minutes} | {live_cell} |"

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
        self.assertIn(self.section + "## What this says", self.suite)

    def test_intro(self):
        self.assertIn("115c828", self.section)
        self.assertIn("66 runs launched, 66 counted, 2026-12-03", self.section)
        self.assertIn("(suite/results/m6)", self.section)
        self.assertIn("(suite/report_m6.py)", self.section)

    def test_comparison_rows(self):
        r = self.r
        lines = self.section.splitlines()
        expected = [
            r.table_row("supermarket-route", "0.18.1", r.base_of("sm"), False),
            r.table_row("supermarket-route", "0.19.0 (M6)", r.m6_recs("sm"), True),
            r.table_row("bus-transfer", "0.18.1", r.base_of("bus"), False),
            r.table_row("bus-transfer", "0.19.0 (M6)", r.m6_recs("bus"), True),
            r.table_row("11 small tasks", "0.18.1", r.base_of("small"), False),
            r.table_row("11 small tasks", "0.19.0 (M6)", r.m6_recs("small"), True),
            r.table_row("11 small tasks", "0.18.1 (Haiku design)",
                        [{"ok": row_ok(x["result"]), "usd": x["usd"], "min": x["min"]}
                         for x in r.small_hd], False),
            r.table_row("7 hard tasks", "0.18.1", r.base_of("hard"), False),
            r.table_row("7 hard tasks", "0.19.0 (M6)", r.m6_recs("hard"), True),
        ]
        for row in expected:
            self.assertIn(row, lines)
        self.assertIn("| supermarket-route | 0.19.0 (M6) | 6 | 5 of 6 | 46.83 (41) | 35 of 36 | 0.601 ± 0.163 | 13.2 ± 4.9 | 3.5 (1 to 6) |",
                      lines)
        self.assertIn("| 7 hard tasks | 0.19.0 (M6) | 21 | 17 of 21 | - | - | 0.061 ± 0.014 | 5.6 ± 1.5 | 3.4 (1 to 5) |",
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
        # The spec expects -21.4. The rule as written (unrounded means) gives -21.349, which prints -21.3.
        self.assertEqual(f"{mix:.1f}", "-21.3")
        self.assertAlmostEqual(mix, -21.349, places=3)
        # Rounding the set means to 3 decimals first (as the SUITE table prints them) gives the -21.4 the spec quotes.
        m6_r = {s: round(statistics.fmean([x["usd"] for x in self.r.m6_of(s)]), 3) for s in ("sm", "bus", "small", "hard")}
        base_r = {s: round(statistics.fmean([x["usd"] for x in self.r.base_of(s)]), 3) for s in ("sm", "bus", "small", "hard")}
        counts = {s: len(self.r.base_of(s)) for s in ("sm", "bus", "small", "hard")}
        new_r = sum(counts[s] * m6_r[s] for s in counts) / sum(counts.values())
        old_r = sum(counts[s] * base_r[s] for s in counts) / sum(counts.values())
        self.assertEqual(f"{pct(new_r, old_r):.1f}", "-21.4")
        lines = self.section.splitlines()
        self.assertIn("| run-weighted | -54.5 percent | at least 20 percent lower | PASS |", lines)
        self.assertIn(f"| same task mix as 0.18.1 | {mix:.1f} percent | at least 20 percent lower | PASS |", lines)
        self.assertIn("| equal weight per task set | -10.4 percent | at least 20 percent lower | FAIL |", lines)
        self.assertIn("Run-weighted is the bar as planned in issue 244.", self.section)

    def test_standard_route_sentence(self):
        sm_change = pct(statistics.fmean([x["usd"] for x in self.r.m6_of("sm")]),
                        statistics.fmean([x["usd"] for x in self.r.base_of("sm")]))
        bus_change = pct(statistics.fmean([x["usd"] for x in self.r.m6_of("bus")]),
                         statistics.fmean([x["usd"] for x in self.r.base_of("bus")]))
        self.assertEqual(round(sm_change), 17)
        self.assertEqual(round(bus_change), 25)
        self.assertIn("On the standard route cost rose by 17 percent on supermarket-route and 25 percent on "
                      "bus-transfer, within noise; the Sonnet designer wrote its own reference solution in 6 of 12 "
                      "runs against 2 of 20 in 0.18.1 (counted from the run transcripts, which are not committed).",
                      self.section)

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


if __name__ == "__main__":
    unittest.main()
