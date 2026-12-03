#!/usr/bin/env python3
"""The M6 section of examples/SUITE.md: Herd 0.19.0 against the recorded 0.18.1 rows.

  python3 examples/suite/report_m6.py [DATA_DIR] [--out FILE]
  python3 examples/suite/report_m6.py --cost FILE [--out FILE]

DATA_DIR defaults to results/m6 next to this script. The 0.18.1 rows come from the committed arm
and hard-result files, relative to this script. --cost FILE reads a JSON object with a "runs" list
of {name, tk, usd} and prints the three cost-bar lines only.

DATA_DIR/control holds the re-run of 0.18.1 on Claude Code 2.1.335 (control.json, scores/m6c-*.json)
and transcripts.json (the Claude Code version of each row, and the turns of two runs). The M6 table
has a Claude Code column from it, and the "Control: same Claude Code" subsection is generated from it.
Every control cell is recomputed from the per-run values; stored means and Welch t must agree.

One refused input refuses the whole command: exit 2, one line on stderr, nothing on stdout, and
--out is not written. Standard library only. Rules: examples/suite/README.md.
"""
import argparse
import json
import math
import os
import re
import statistics
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DATA = HERE / "results" / "m6"
SM_ARM = HERE.parent / "supermarket-route" / "suite" / "arms" / "arm-haiku-herd.json"
BUS_ARM = HERE.parent / "bus-transfer" / "arms" / "arm-haiku-herd.json"
HARD_RESULTS = HERE.parent / "swe-verified" / "results" / "hard-0.18.1.json"
SETS = ("sm", "bus", "small", "hard")
SET_NAME = {"sm": "supermarket-route", "bus": "bus-transfer", "small": "11 small tasks",
            "hard": "7 hard tasks"}
SMALL_TK = tuple(f"ref{i}" for i in range(1, 7)) + tuple(f"swe{i}" for i in range(1, 6))
HARD_TK = tuple(f"swh{i}" for i in range(1, 8))
ROUTES = ("fix", "standard")
BANNED = ("/Users/", "/private/", "/var/", "/home/")
RUN_KEYS = ("name", "tk", "usd", "min", "passed", "live_at_start")
BOUND_KEYS = ("quality", "quality_max", "bad_inputs", "probe")
ARM_KEYS = ("fully_correct", "quality", "quality_max", "bad_inputs", "bad_inputs_max", "usd", "minutes")
PROBE_TOTAL = re.compile(r"\|\s*(\d+) of (\d+)\s*\|\s*$")
DATE = "2026-12-03"
ALPHA = 0.05
BAR_PERCENT = 20.0
CONTROL_TASKS = ("sm", "bus")
CONTROL_ARMS = ("m6c", "m6g")
CONTROL_ROWS = ("sm_018", "sm_m6", "bus_018", "bus_m6", "small_018", "small_m6", "small_018_hd",
                "hard_018", "hard_m6", "sm_control", "bus_control")
CONTROL_NAME = re.compile(r"(m6c|m6g)-(sm|bus)-r\d\d")
VERSION = re.compile(r"\d+\.\d+\.\d+")
LONG_OUT_TOKENS = 30000
TOL_MEAN = 1e-6
TOL_T = 0.0006
TOL_USD_FINAL = 0.00051
TOL_USD_SCORE = 0.0051
TOL_MIN = 0.0051
REFUSE_T = 1.96


class Refused(Exception):
    """Input that must not be reported. The message is the one-line reason."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused(message)


def reject_constant(name):
    raise Refused(f"{name} is not a valid JSON number")


def no_repeated_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise Refused("key repeated within one object")
        obj[key] = value
    return obj


def read_json(path):
    name = Path(path).name
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise Refused(f"{name}: cannot read file: {e.strerror}")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Refused(f"{name}: not UTF-8")
    for bad in BANNED:
        if bad in text:
            raise Refused(f"{name}: contains an absolute local path ({bad.strip('/')})")
    try:
        return json.loads(text, object_pairs_hook=no_repeated_keys, parse_constant=reject_constant)
    except RecursionError:
        raise Refused(f"{name}: JSON nested too deeply")
    except ValueError as e:
        raise Refused(f"{name}: invalid JSON: {e}")


def as_object(value, what):
    if not isinstance(value, dict):
        raise Refused(f"{what} is not an object")
    return value


def as_list(value, what):
    if not isinstance(value, list) or not value:
        raise Refused(f"{what} must be a non-empty list")
    return value


def need(obj, key, what):
    if key not in obj:
        raise Refused(f"{what} is missing {key}")
    return obj[key]


def as_text(value, what):
    if not isinstance(value, str) or value == "":
        raise Refused(f"{what} must be a non-empty string")
    if any(ord(ch) < 32 for ch in value):
        raise Refused(f"{what} has a control character")
    return value


def as_number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Refused(f"{what} must be a number")
    try:
        x = float(value)
    except OverflowError:
        raise Refused(f"{what} is too large")
    if not math.isfinite(x) or x < 0:
        raise Refused(f"{what} must be a finite number of 0 or more")
    return x


def as_count(value, what):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Refused(f"{what} must be an integer of 0 or more")
    return value


def as_flag(value, what):
    if not isinstance(value, bool):
        raise Refused(f"{what} must be true or false")
    return value


def as_real(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise Refused(f"{what} must be a finite number")
    return float(value)


def task_set(tk):
    if not isinstance(tk, str):
        raise Refused("tk must be a string")
    if tk in ("sm", "bus"):
        return tk
    if tk in SMALL_TK:
        return "small"
    if tk in HARD_TK:
        return "hard"
    raise Refused(f"unknown tk {tk!r}")


def canon(value):
    return json.dumps(value, sort_keys=True)


def load_cost_runs(path):
    data = as_object(read_json(path), path.name)
    runs = as_list(need(data, "runs", path.name), "runs")
    out, names = [], set()
    for raw in runs:
        raw = as_object(raw, "a run")
        name = as_text(need(raw, "name", "a run"), "name")
        if name in names:
            raise Refused(f"repeated run name {name}")
        names.add(name)
        out.append({"name": name, "set": task_set(need(raw, "tk", name)),
                    "usd": as_number(need(raw, "usd", name), "usd")})
    return out


def small_rows(path):
    """The two baseline-small lists: default (Sonnet design) and haiku_design, one row per small task."""
    small = as_object(read_json(path), path.name)
    out = {}
    for key in ("default", "haiku_design"):
        rows = []
        for raw in as_list(need(small, key, path.name), key):
            raw = as_object(raw, "a baseline-small row")
            name = as_text(need(raw, "name", "a baseline-small row"), "name")
            head = name.split("-")[0]
            if key == "default":
                tk = head
            else:
                m = re.fullmatch(r"hd(\d\d)", head)
                if not m or not 1 <= int(m.group(1)) <= len(SMALL_TK):
                    raise Refused(f"unknown haiku_design row {name}")
                tk = SMALL_TK[int(m.group(1)) - 1]
            if tk not in SMALL_TK:
                raise Refused(f"unknown tk in row {name}")
            rows.append({"tk": tk, "ok": row_passed(as_text(need(raw, "result", name), "result")),
                         "usd": as_number(need(raw, "usd", name), "usd"),
                         "min": as_number(need(raw, "min", name), "min")})
        if sorted(r["tk"] for r in rows) != sorted(SMALL_TK):
            raise Refused(f"{path.name}: {key} must hold one row for each small task")
        out[key] = rows
    return out


def row_passed(result):
    if "resolved=" in result:
        return "resolved=yes" in result
    return "structure=pass" in result and "behaviour=pass" in result


def load_base(small):
    """0.18.1 rows: sm and bus from the arm files, hard from hard-0.18.1.json, small from baseline-small."""
    base = {}
    for key, path in (("sm", SM_ARM), ("bus", BUS_ARM)):
        arm = as_object(read_json(path), path.name)
        recs = []
        for raw in as_list(need(arm, "runs", path.name), "runs"):
            raw = as_object(raw, "a run")
            for k in ARM_KEYS:
                need(raw, k, path.name)
            recs.append({"ok": as_flag(raw["fully_correct"], "fully_correct"),
                         "quality": as_number(raw["quality"], "quality"),
                         "qmax": as_number(raw["quality_max"], "quality_max"),
                         "bad": as_count(raw["bad_inputs"], "bad_inputs"),
                         "bad_total": as_count(raw["bad_inputs_max"], "bad_inputs_max"),
                         "usd": as_number(raw["usd"], "usd"), "min": as_number(raw["minutes"], "minutes"),
                         "live": None})
        base[key] = recs
    base["hard"] = []
    for raw in as_list(read_json(HARD_RESULTS), "hard-0.18.1.json"):
        raw = as_object(raw, "a hard row")
        if raw.get("arm") != "herd":
            continue
        name = as_text(need(raw, "name", "a hard row"), "name")
        if name.split("-")[0] not in HARD_TK:
            raise Refused(f"unknown hard row {name}")
        base["hard"].append({"tk": name.split("-")[0],
                             "ok": row_passed(as_text(need(raw, "result", name), "result")),
                             "usd": as_number(need(raw, "usd", name), "usd"),
                             "min": as_number(need(raw, "min", name), "min")})
    base["small"] = small["default"]
    base["small_hd"] = small["haiku_design"]
    return base


def load_m6_runs(final):
    names, runs = set(), []
    for raw in as_list(need(final, "runs", "final.json"), "runs"):
        raw = as_object(raw, "a run")
        for key in RUN_KEYS:
            need(raw, key, "a run")
        name = as_text(raw["name"], "name")
        if name in names:
            raise Refused(f"repeated run name {name}")
        names.add(name)
        rec = {"name": name, "tk": raw["tk"], "set": task_set(raw["tk"]), "raw": raw,
               "usd": as_number(raw["usd"], "usd"), "min": as_number(raw["min"], "min"),
               "ok": as_flag(raw["passed"], "passed"),
               "live": as_count(raw["live_at_start"], "live_at_start")}
        if rec["set"] in ("sm", "bus"):
            add_bounds(rec, raw)
        runs.append(rec)
    if len({r["qmax"] for r in runs if "qmax" in r}) > 1:
        raise Refused("quality_max differs between runs")
    return runs


def add_bounds(rec, raw):
    for key in BOUND_KEYS:
        need(raw, key, rec["name"])
    rec["quality"] = as_number(raw["quality"], "quality")
    rec["qmax"] = as_number(raw["quality_max"], "quality_max")
    if rec["quality"] > rec["qmax"]:
        raise Refused(f"quality is over quality_max in {rec['name']}")
    rec["bad"] = as_count(raw["bad_inputs"], "bad_inputs")
    m = PROBE_TOTAL.search(as_text(raw["probe"], "probe"))
    if not m:
        raise Refused(f"probe of {rec['name']} does not end in a bad inputs count")
    rec["bad_total"] = int(m.group(2))
    if rec["bad"] > rec["bad_total"]:
        raise Refused(f"bad_inputs is over the probe total in {rec['name']}")


def check_score_files(scores, runs):
    if not scores.is_dir():
        raise Refused("scores folder is missing or not a folder")
    by_name = {r["name"]: r for r in runs}
    scored = set()
    for path in sorted(scores.glob("*.json")):
        score = as_object(read_json(path), path.name)
        name = as_text(need(score, "name", path.name), "name")
        if name != path.stem:
            raise Refused(f"{path.name}: name field differs from the file name")
        if name in scored:
            raise Refused(f"repeated run name {name} across score files")
        if name not in by_name:
            raise Refused(f"{path.name}: no run of that name in final.json")
        for key, value in score.items():
            if key not in by_name[name]["raw"] or canon(by_name[name]["raw"][key]) != canon(value):
                raise Refused(f"{path.name} disagrees with final.json on {key}")
        scored.add(name)
    for name in sorted(by_name.keys() - scored):
        raise Refused(f"run {name} in final.json has no score file")


def attach_routes(routes, runs):
    for rec in runs:
        if rec["name"] not in routes:
            raise Refused(f"run {rec['name']} has no route in routes.json")
        entry = as_object(routes[rec["name"]], f"the route of {rec['name']}")
        for side in ("start", "end"):
            if need(entry, side, rec["name"]) not in ROUTES:
                raise Refused(f"route {side} must be fix or standard in {rec['name']}")
        rec["start"], rec["end"] = entry["start"], entry["end"]


def load_m6(data_dir):
    if not data_dir.is_dir():
        raise Refused("data folder is missing or not a folder")
    final = as_object(read_json(data_dir / "final.json"), "final.json")
    runs = load_m6_runs(final)
    check_score_files(data_dir / "scores", runs)
    attach_routes(as_object(read_json(data_dir / "routes.json"), "routes.json"), runs)
    for key in ("runs_launched", "runs_counted", "herd", "model"):
        need(final, key, "final.json")
    return {"runs": runs, "small": small_rows(data_dir / "baseline-small.json"),
            "control": load_control(data_dir / "control", runs),
            "launched": as_count(final["runs_launched"], "runs_launched"),
            "counted": as_count(final["runs_counted"], "runs_counted"),
            "herd": as_text(final["herd"], "herd"), "model": as_text(final["model"], "model")}


def control_run(raw, arm, tk, names):
    raw = as_object(raw, "a control run")
    name = as_text(need(raw, "name", "a control run"), "name")
    m = CONTROL_NAME.fullmatch(name)
    if not m or m.group(1) != arm or m.group(2) != tk:
        raise Refused(f"run {name} is not named {arm}-{tk}-rNN")
    if name in names:
        raise Refused(f"repeated run name {name}")
    names.add(name)
    rec = {"name": name, "tk": tk, "arm": arm,
           "ok": as_flag(need(raw, "passed", name), "passed"),
           "quality": as_number(need(raw, "quality", name), "quality"),
           "bad": as_count(need(raw, "bad_inputs", name), "bad_inputs"),
           "usd": as_number(need(raw, "usd", name), "usd"),
           "min": as_number(need(raw, "min", name), "min"),
           "out": as_count(need(raw, "sonnet_out", name), "sonnet_out"),
           "long": as_flag(need(raw, "long", name), "long")}
    if (rec["out"] > LONG_OUT_TOKENS) != rec["long"]:
        raise Refused(f"the long flag of {name} differs from sonnet_out")
    return rec


def check_aggregates(node, runs, label):
    if as_count(need(node, "n", label), "n") != len(runs):
        raise Refused(f"{label}.n differs from its runs")
    if as_count(need(node, "correct", label), "correct") != sum(r["ok"] for r in runs):
        raise Refused(f"{label}.correct differs from its runs")
    if as_count(need(node, "long", label), "long") != sum(r["long"] for r in runs):
        raise Refused(f"{label}.long differs from its runs")
    usd_mean = as_number(need(node, "usd_mean", label), "usd_mean")
    if abs(usd_mean - mean([r["usd"] for r in runs])) > TOL_MEAN:
        raise Refused(f"{label}.usd_mean differs from its runs")


def welch(a, b):
    """Welch t of a minus b, and its Welch-Satterthwaite degrees of freedom."""
    if len(a) < 2 or len(b) < 2:
        raise Refused("a Welch test needs 2 or more runs in each arm")
    va, vb = statistics.variance(a), statistics.variance(b)
    if va <= 0 or vb <= 0:
        raise Refused("a Welch test needs a non-zero variance in each arm")
    na, nb = len(a), len(b)
    se2 = va / na + vb / nb
    t = (mean(a) - mean(b)) / math.sqrt(se2)
    df = se2 ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    return t, df


def load_versions(transcripts):
    rows = as_object(need(transcripts, "claude_code", "transcripts.json"), "claude_code")
    if set(rows) - set(CONTROL_ROWS):
        raise Refused("claude_code has a row that is not one of the report rows")
    out = {}
    for row in CONTROL_ROWS:
        if row not in rows:
            raise Refused(f"claude_code has no row {row}")
        counts = as_object(rows[row], f"claude_code {row}")
        if not counts:
            raise Refused(f"claude_code row {row} is empty")
        out[row] = {}
        for version, n in counts.items():
            if not VERSION.fullmatch(version):
                raise Refused(f"{version!r} in row {row} is not a version like 2.1.335")
            count = as_count(n, f"the run count of {version} in {row}")
            if count < 1:
                raise Refused(f"the run count of {version} in {row} must be a positive integer")
            out[row][version] = count
    for tk in CONTROL_TASKS:
        if len(out[f"{tk}_control"]) != 1 or set(out[f"{tk}_control"]) != set(out[f"{tk}_m6"]):
            raise Refused(f"{tk}_control must be one version, the same as {tk}_m6")
    return out


def load_turns(transcripts, runs):
    turns = as_object(need(transcripts, "turns", "transcripts.json"), "turns")
    out = {}
    for name, entries in turns.items():
        if name not in runs:
            raise Refused(f"turns of {name}: no run of that name in control.json")
        rows = as_list(entries, f"turns of {name}")
        if len(rows) < 2:
            raise Refused(f"{name} has fewer than 2 turns")
        parsed = []
        for raw in rows:
            raw = as_object(raw, f"a turn of {name}")
            parsed.append({"usd": as_number(need(raw, "usd", name), "usd"),
                           "min": as_number(need(raw, "min", name), "min")})
        last, run = parsed[-1], runs[name]
        if abs(last["usd"] - run["usd"]) > TOL_USD_FINAL or abs(last["min"] - run["min"]) > TOL_MIN:
            raise Refused(f"the last turn of {name} differs from its run")
        out[name] = parsed
    return out


def check_control_scores(scores, runs, turns):
    if not scores.is_dir():
        raise Refused("control scores folder is missing or not a folder")
    seen = set()
    for path in sorted(scores.glob("*.json")):
        score = as_object(read_json(path), path.name)
        name = as_text(need(score, "name", path.name), "name")
        if name != path.stem:
            raise Refused(f"{path.name}: name field differs from the file name")
        if name in seen:
            raise Refused(f"repeated run name {name} across score files")
        if name not in runs:
            raise Refused(f"{path.name}: no m6c run of that name in control.json")
        seen.add(name)
        check_control_score(path.name, score, runs[name], turns)
    for name in sorted(runs.keys() - seen):
        raise Refused(f"run {name} in control.json has no score file")


def check_control_score(label, score, run, turns):
    """One m6c score file against its run in control.json. Sets the run's bad_total from the probe."""
    if as_flag(need(score, "passed", label), "passed") != run["ok"]:
        raise Refused(f"{label} disagrees with control.json on passed")
    if as_number(need(score, "quality", label), "quality") != run["quality"]:
        raise Refused(f"{label} disagrees with control.json on quality")
    if as_count(need(score, "bad_inputs", label), "bad_inputs") != run["bad"]:
        raise Refused(f"{label} disagrees with control.json on bad_inputs")
    m = PROBE_TOTAL.search(as_text(need(score, "probe", label), "probe"))
    if not m or int(m.group(1)) > int(m.group(2)):
        raise Refused(f"the probe of {label} does not end in a bad inputs count")
    run["bad_total"] = int(m.group(2))
    if run["bad"] > run["bad_total"]:
        raise Refused(f"bad_inputs is over the probe total in {run['name']}")
    usd = as_number(need(score, "usd", label), "usd")
    mins = as_number(need(score, "min", label), "min")
    blank = usd == 0 and mins == 0 and need(score, "subtype", label) is None and run["name"] in turns
    if not blank and (abs(usd - run["usd"]) > TOL_USD_SCORE or abs(mins - run["min"]) > TOL_MIN):
        raise Refused(f"{label} disagrees with control.json on usd or min")


def check_m6g(arms, final_runs):
    for tk in CONTROL_TASKS:
        final = {r["name"]: r for r in final_runs if r["set"] == tk}
        ctl = arms[(tk, "m6g")]
        if {r["name"] for r in ctl} != set(final):
            raise Refused(f"the m6g runs of {tk} differ from final.json")
        for r in ctl:
            f = final[r["name"]]
            if r["ok"] != f["ok"] or r["quality"] != f["quality"] or r["bad"] != f["bad"]:
                raise Refused(f"{r['name']} disagrees with final.json on passed, quality or bad_inputs")
            if abs(r["usd"] - f["usd"]) > TOL_USD_FINAL or abs(r["min"] - f["min"]) > TOL_MIN:
                raise Refused(f"{r['name']} disagrees with final.json on usd or min")
            r["bad_total"] = f["bad_total"]


def load_control(control_dir, final_runs):
    if not control_dir.is_dir():
        raise Refused("control folder is missing or not a folder")
    data = as_object(read_json(control_dir / "control.json"), "control.json")
    tasks = as_object(need(data, "tasks", "control.json"), "tasks")
    transcripts = as_object(read_json(control_dir / "transcripts.json"), "transcripts.json")
    names, arms = set(), {}
    for tk in CONTROL_TASKS:
        node = as_object(need(tasks, tk, "tasks"), f"tasks.{tk}")
        for arm in CONTROL_ARMS:
            label = f"tasks.{tk}.{arm}"
            anode = as_object(need(node, arm, f"tasks.{tk}"), label)
            raws = as_list(need(anode, "runs", label), "runs")
            arms[(tk, arm)] = [control_run(r, arm, tk, names) for r in raws]
            check_aggregates(anode, arms[(tk, arm)], label)
        welch_node = as_object(need(node, "welch_usd_c_vs_g", f"tasks.{tk}"), f"tasks.{tk}.welch_usd_c_vs_g")
        stored_t = as_real(need(welch_node, "t", f"tasks.{tk}.welch_usd_c_vs_g"), "t")
        t, _ = welch([r["usd"] for r in arms[(tk, "m6c")]], [r["usd"] for r in arms[(tk, "m6g")]])
        if abs(t - stored_t) > TOL_T:
            raise Refused(f"the stored Welch t of {tk} differs from its runs")
        if abs(t) >= REFUSE_T:
            raise Refused(f"the $ Welch |t| of {tk} is {abs(t):.2f}, 1.96 or more: the attribution is unsupported")
    runs = {r["name"]: r for tk in CONTROL_TASKS for arm in CONTROL_ARMS for r in arms[(tk, arm)]}
    check_m6g(arms, final_runs)
    m6c = {name: r for name, r in runs.items() if r["arm"] == "m6c"}
    turns = load_turns(transcripts, runs)
    check_control_scores(control_dir / "scores", m6c, turns)
    return {"arms": arms, "turns": turns, "versions": load_versions(transcripts)}


def check_sets(runs):
    for s in SETS:
        if not any(r["set"] == s for r in runs):
            raise Refused(f"task set {s} has no run")


def mean(xs):
    return statistics.fmean(xs)


def pct(new, old):
    return 100.0 * (new - old) / old


def p_lower(k1, n1, k0, n0):
    """One-sided Fisher exact p: k1 of n1 correct or fewer, if both arms were the same (hypergeometric)."""
    big_k, big_n = k1 + k0, n1 + n0
    total = sum(math.comb(big_k, i) * math.comb(big_n - big_k, n1 - i) for i in range(0, k1 + 1))
    return total / math.comb(big_n, n1)


def cost_changes(m6, base):
    """m6, base: dict set -> list of usd. Returns the three changes in percent, run-weighted first."""
    m6_all = [u for s in SETS for u in m6[s]]
    base_all = [u for s in SETS for u in base[s]]
    run_w = pct(mean(m6_all), mean(base_all))
    m6_mean = {s: mean(m6[s]) for s in SETS}
    n_base = sum(len(base[s]) for s in SETS)
    mix = sum(len(base[s]) * m6_mean[s] for s in SETS) / n_base
    mix_change = pct(mix, mean(base_all))
    equal = pct(mean([m6_mean[s] for s in SETS]), mean([mean(base[s]) for s in SETS]))
    return run_w, mix_change, equal


def cost_lines(changes):
    run_w, mix_change, equal = changes
    return (f"run-weighted: {run_w:.1f} percent\n"
            f"same task mix as 0.18.1: {mix_change:.1f} percent\n"
            f"equal weight per task set: {equal:.1f} percent\n")


def version_cell(counts):
    items = sorted(counts.items(), key=lambda kv: [int(x) for x in kv[0].split(".")])
    if len(items) == 1:
        return items[0][0]
    return ", ".join(f"{version} ({n})" for version, n in items)


def summary_cells(label, herd, version, recs, qmax):
    n = len(recs)
    cells = [label, herd, version, str(n), f"{sum(r['ok'] for r in recs)} of {n}"]
    if "quality" in recs[0]:
        q = [r["quality"] for r in recs]
        cells.append(f"{mean(q):.2f} ({int(min(q))})")
    else:
        cells.append("-")
    if "bad" in recs[0]:
        cells.append(f"{sum(r['bad'] for r in recs)} of {sum(r['bad_total'] for r in recs)}")
    else:
        cells.append("-")
    usd = [r["usd"] for r in recs]
    mins = [r["min"] for r in recs]
    cells.append(f"{mean(usd):.3f} ± {statistics.stdev(usd):.3f}" if n > 1 else f"{mean(usd):.3f}")
    cells.append(f"{mean(mins):.1f} ± {statistics.stdev(mins):.1f}" if n > 1 else f"{mean(mins):.1f}")
    if recs[0].get("live") is not None:
        live = [r["live"] for r in recs]
        cells.append(f"{mean(live):.1f} ({min(live)} to {max(live)})")
    else:
        cells.append("-")
    return "| " + " | ".join(cells) + " |"


def route_of(run):
    return run["start"] if run["start"] == run["end"] else f"{run['start']}, converted to {run['end']}"


def intro(data):
    commit = data["herd"].split()[0]
    return (f"Herd at commit {commit} on `herd/m6` (the runs say 0.18.2+), released as 0.19.0. Model "
            f"{data['model']}, default settings: {data['launched']} runs launched, {data['counted']} "
            f"counted, {DATE}. The 0.18.1 rows are the recorded results and were not re-run. Data: "
            "[`suite/results/m6`](suite/results/m6). Script: [`suite/report_m6.py`](suite/report_m6.py).")


def comparison_table(base, m6, qmax, ver):
    lines = [f"| Task set | Herd | Claude Code | Runs | Correct | Quality mean of {qmax} (min) | "
             "Bad inputs handled | $ per run | Minutes per run | Runs live at start (mean, min to max) |",
             "| --- |" + " --- |" * 9]
    cell = {k: version_cell(v) for k, v in ver.items()}
    for s in ("sm", "bus"):
        lines.append(summary_cells(SET_NAME[s], "0.18.1", cell[f"{s}_018"], base[s], qmax))
        lines.append(summary_cells(SET_NAME[s], "0.19.0 (M6)", cell[f"{s}_m6"], m6[s], qmax))
    lines.append(summary_cells(SET_NAME["small"], "0.18.1", cell["small_018"], base["small"], qmax))
    lines.append(summary_cells(SET_NAME["small"], "0.19.0 (M6)", cell["small_m6"], m6["small"], qmax))
    lines.append(summary_cells(SET_NAME["small"], "0.18.1 (Haiku design)", cell["small_018_hd"],
                               base["small_hd"], qmax))
    lines.append(summary_cells(SET_NAME["hard"], "0.18.1", cell["hard_018"], base["hard"], qmax))
    lines.append(summary_cells(SET_NAME["hard"], "0.19.0 (M6)", cell["hard_m6"], m6["hard"], qmax))
    return lines


def routes_table(m6):
    lines = ["| Task set | Runs | Standard from start | Fix throughout | Fix converted to standard |",
             "| --- | --- | --- | --- | --- |"]
    for s in SETS:
        rs = m6[s]
        std = [r for r in rs if r["start"] == "standard"]
        fix = [r for r in rs if r["start"] == "fix" and r["end"] == "fix"]
        conv = [r for r in rs if r["start"] == "fix" and r["end"] == "standard"]
        lines.append(f"| {SET_NAME[s]} | {len(rs)} | {len(std)} | {len(fix)} | "
                     f"{', '.join(r['name'] for r in conv) or '-'} |")
    return lines


def right_to_wrong(base, m6, small):
    base_ok = {}
    for tk in SMALL_TK:
        base_ok[tk] = all(r["ok"] for r in small["default"] if r["tk"] == tk)
    for tk in HARD_TK:
        rows = [r for r in base["hard"] if r["tk"] == tk]
        base_ok[tk] = bool(rows) and all(r["ok"] for r in rows)
    sm_all = all(r["ok"] for r in base["sm"])
    bus_all = all(r["ok"] for r in base["bus"])
    lines = []
    for r in m6["sm"]:
        if not r["ok"] and sm_all:
            lines.append(f"- {r['name']} (quality {int(r['quality'])} of {int(r['qmax'])}, route {route_of(r)})")
    for r in m6["bus"]:
        if not r["ok"] and bus_all:
            lines.append(f"- {r['name']} (route {route_of(r)})")
    for r in m6["small"] + m6["hard"]:
        if not r["ok"] and base_ok.get(r["tk"], False):
            lines.append(f"- {r['name']} (route {route_of(r)})")
    return lines


def quality_table(base, m6, small):
    lines = []
    for s, ref in (("sm", base["sm"]), ("bus", base["bus"]), ("small", small["default"]),
                   ("hard", base["hard"])):
        rs = m6[s]
        p_c = p_lower(sum(r["ok"] for r in rs), len(rs), sum(r["ok"] for r in ref), len(ref))
        if s in ("sm", "bus"):
            p_b = p_lower(sum(r["bad"] for r in rs), sum(r["bad_total"] for r in rs),
                          sum(r["bad"] for r in ref), sum(r["bad_total"] for r in ref))
            p_b_text = f"{p_b:.4f}"
            ok = p_c >= ALPHA and p_b >= ALPHA
        else:
            p_b_text = "-"
            ok = p_c >= ALPHA
        lines.append(f"| {SET_NAME[s]} | {p_c:.4f} | {p_b_text} | {'PASS' if ok else 'FAIL'} |")
    return lines


def cost_table(base, m6, small):
    changes = cost_changes({s: [r["usd"] for r in m6[s]] for s in SETS},
                           {"sm": [r["usd"] for r in base["sm"]], "bus": [r["usd"] for r in base["bus"]],
                            "small": [r["usd"] for r in small["default"]],
                            "hard": [r["usd"] for r in base["hard"]]})
    names = ("run-weighted", "same task mix as 0.18.1", "equal weight per task set")
    lines = []
    for name, change in zip(names, changes):
        verdict = "PASS" if change <= -BAR_PERCENT else "FAIL"
        lines.append(f"| {name} | {change:.1f} percent | at least 20 percent lower | {verdict} |")
    return lines


def rounding_sentence(base, m6, small):
    """The release request quoted -21.4 for the same task mix; rounding an input before dividing gives that."""
    ref = {"sm": base["sm"], "bus": base["bus"], "small": small["default"], "hard": base["hard"]}
    old = round(mean([r["usd"] for s in SETS for r in ref[s]]), 4)
    new = sum(len(ref[s]) * mean([r["usd"] for r in m6[s]]) for s in SETS) / sum(len(ref[s]) for s in SETS)
    return (f"The release request quoted -21.4 percent for the same task mix. Dividing by the 0.18.1 mean "
            f"rounded to ${old:.4f} gives {pct(new, old):.1f} percent. The table rounds only the result.")


def control_stats(ctl, base):
    out = {}
    for tk in CONTROL_TASKS:
        c, g = ctl["arms"][(tk, "m6c")], ctl["arms"][(tk, "m6g")]
        t_usd, df_usd = welch([r["usd"] for r in c], [r["usd"] for r in g])
        t_min, df_min = welch([all_minutes(r, ctl["turns"]) for r in c], [all_minutes(r, ctl["turns"]) for r in g])
        t_rec, _ = welch([r["usd"] for r in c], [r["usd"] for r in base[tk]])
        out[tk] = {"c_usd": mean([r["usd"] for r in c]), "g_usd": mean([r["usd"] for r in g]),
                   "t_usd": t_usd, "df_usd": df_usd, "t_min": t_min, "df_min": df_min, "t_rec": t_rec}
    return out


def all_minutes(rec, turns):
    if rec["name"] in turns:
        return sum(t["min"] for t in turns[rec["name"]])
    return rec["min"]


def control_sentence(base, m6, stats, version):
    sm_change = pct(mean([r["usd"] for r in m6["sm"]]), mean([r["usd"] for r in base["sm"]]))
    bus_change = pct(mean([r["usd"] for r in m6["bus"]]), mean([r["usd"] for r in base["bus"]]))
    sm, bus = stats["sm"], stats["bus"]
    return (f"On the standard route cost rose by {sm_change:.0f} percent on supermarket-route and "
            f"{bus_change:.0f} percent on bus-transfer against the recorded 0.18.1 rows. The control below "
            f"runs both Herd versions on Claude Code {version}, and the rise comes with the Claude Code "
            f"version, not with Herd 0.19.0: the 0.18.1 re-run cost ${sm['c_usd']:.3f} and "
            f"${bus['c_usd']:.3f} per run against ${sm['g_usd']:.3f} and ${bus['g_usd']:.3f} for 0.19.0 "
            f"(Welch t {sm['t_usd']:.2f} and {bus['t_usd']:.2f}, not significant).")


def control_row(label, herd, version, recs, turns):
    n = len(recs)
    q = [r["quality"] for r in recs]
    usd = [r["usd"] for r in recs]
    mins = [r["min"] for r in recs]
    alls = [all_minutes(r, turns) for r in recs]
    cells = [label, herd, version, str(n), f"{sum(r['ok'] for r in recs)} of {n}",
             f"{mean(q):.2f} ({int(min(q))})", f"{sum(r['bad'] for r in recs)} of {sum(r['bad_total'] for r in recs)}",
             f"{mean(usd):.3f} ± {statistics.stdev(usd):.3f}",
             f"{mean(mins):.1f} ± {statistics.stdev(mins):.1f}",
             f"{mean(alls):.1f} ± {statistics.stdev(alls):.1f}",
             f"{sum(r['long'] for r in recs)} of {n}"]
    return "| " + " | ".join(cells) + " |"


def control_section(data, base, qmax, stats):
    ctl = data["control"]
    ver, turns = {k: version_cell(v) for k, v in ctl["versions"].items()}, ctl["turns"]
    lines = ["### Control: same Claude Code", "",
             f"Herd v0.18.1 re-run on Claude Code {ver['sm_m6']}, next to 0.19.0 (M6) on the same version. "
             f"Model {data['model']}, six runs per cell, same tasks and checks as M6. Data: "
             "[`suite/results/m6/control`](suite/results/m6/control).", "",
             f"| Task set | Herd | Claude Code | Runs | Correct | Quality mean of {qmax} (min) | Bad inputs handled | "
             "$ per run | Minutes per run (as recorded) | Minutes per run (all turns) | Long designers |",
             "| --- |" + " --- |" * 10]
    for tk in CONTROL_TASKS:
        lines.append(control_row(SET_NAME[tk], "0.18.1 (re-run)", ver[f"{tk}_control"],
                                 ctl["arms"][(tk, "m6c")], turns))
        lines.append(control_row(SET_NAME[tk], "0.19.0 (M6)", ver[f"{tk}_m6"],
                                 ctl["arms"][(tk, "m6g")], turns))
    lines += ["", "| Task set | Welch t (df), $ per run | Welch t (df), minutes (all turns) |",
              "| --- | --- | --- |"]
    for tk in CONTROL_TASKS:
        s = stats[tk]
        lines.append(f"| {SET_NAME[tk]} | {s['t_usd']:.2f} ({s['df_usd']:.1f}) | "
                     f"{s['t_min']:.2f} ({s['df_min']:.1f}) |")
    long_turns = "; ".join(f"{name} had {len(turns[name])} turns of "
                           + ", ".join(f"{t['min']:.1f}" for t in turns[name]) + " min" for name in sorted(turns))
    sm, bus = stats["sm"], stats["bus"]
    lines += ["",
              "Long designer: more than 30,000 Sonnet output tokens in the run. Minutes as recorded are the last "
              f"turn's duration. Runs with more than one turn: {long_turns}. All turns is the sum of the turn "
              "durations, not wall clock. The score file of m6c-bus-r05 shows usd 0 and min 0 because its "
              "transcript did not end in a result line; its cost is the result line's, as in control.json.",
              "",
              "Limits: six runs per cell, so a smaller difference between the versions cannot be ruled out. "
              "The re-run against the recorded 0.18.1 rows is within noise too (Welch t "
              f"{sm['t_rec']:.2f} on supermarket-route and {bus['t_rec']:.2f} on bus-transfer, $ per run, "
              "re-run minus recorded). Versions are copied from run transcripts that are not committed. The "
              "supermarket-route arm file says 2.1.332, but its ten transcripts report 2.1.333."]
    return lines


def build_section(data):
    runs = data["runs"]
    check_sets(runs)
    small = data["small"]
    base = load_base(small)
    m6 = {s: [r for r in runs if r["set"] == s] for s in SETS}
    ctl = data["control"]
    counts = {"sm_018": len(base["sm"]), "sm_m6": len(m6["sm"]), "bus_018": len(base["bus"]),
              "bus_m6": len(m6["bus"]), "small_018": len(base["small"]), "small_m6": len(m6["small"]),
              "small_018_hd": len(base["small_hd"]), "hard_018": len(base["hard"]),
              "hard_m6": len(m6["hard"]), "sm_control": len(ctl["arms"][("sm", "m6c")]),
              "bus_control": len(ctl["arms"][("bus", "m6c")])}
    for row in CONTROL_ROWS:
        if sum(ctl["versions"][row].values()) != counts[row]:
            raise Refused(f"claude_code row {row} has {sum(ctl['versions'][row].values())} runs, "
                          f"not {counts[row]}")
    qmax = int(m6["sm"][0]["qmax"]) if m6["sm"] else 48
    lines = ["## M6: Herd 0.19.0", "", intro(data), ""]
    lines += comparison_table(base, m6, qmax, ctl["versions"])
    lines += ["", "### Routes taken", "",
              "The route at `herd init` (start) and the route in task.toml at the end of the run (end).",
              ""] + routes_table(m6)
    lines += ["", "### Right-to-wrong runs", "",
              "M6 runs that failed where 0.18.1 passed. The supermarket-route 0.18.1 runs were all correct; "
              "for the small set the 0.18.1 default run of the same task passed; for the hard set all three "
              "0.18.1 runs of the same instance passed.", ""]
    lines += right_to_wrong(base, m6, small)
    converted = [r for r in runs if r["start"] == "fix" and r["end"] == "standard"]
    lines += ["", "Converted from the fix route to the standard route: "
              + ", ".join(f"{r['name']} ({'passed' if r['ok'] else 'failed'})" for r in converted) + "."]
    lines += ["", "### Quality bar", "",
              "One-sided Fisher exact test on the correct runs, and on the bad inputs handled of the total, "
              "against 0.18.1: p is the chance of this few correct runs or fewer if both were equally good. "
              "PASS when every p is 0.05 or more.", "",
              "| Task set | p (correct lower) | p (bad inputs lower) | Result |", "| --- | --- | --- | --- |"]
    lines += quality_table(base, m6, small)
    lines += ["", "### Cost bar", "",
              "Cost bar: $ per run at least 20 percent lower than 0.18.1, in three weightings. "
              "Run-weighted is the bar as planned in issue 244.", "",
              "| Weighting | Change | Bar | Result |", "| --- | --- | --- | --- |"]
    lines += cost_table(base, m6, small)
    lines += ["", rounding_sentence(base, m6, small)]
    stats = control_stats(ctl, base)
    lines += ["", control_sentence(base, m6, stats, version_cell(ctl["versions"]["sm_m6"]))]
    lines += [""] + control_section(data, base, qmax, stats)
    return "\n".join(lines) + "\n"


def emit(text, out):
    data = text.encode("utf-8")
    if out is None:
        sys.stdout.buffer.write(data)
        return
    write_whole(out, data)


def write_whole(path, data):
    """Replace path only after all of data is on disk, so a failed write leaves the old file."""
    target = os.path.realpath(path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(tmp, 0o666 & ~mask)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def fail(message):
    print(f"report_m6.py: {' '.join(str(message).split())}", file=sys.stderr)
    return 2


def main(argv=None):
    parser = Parser(description="The M6 section of SUITE.md, or the cost-bar lines.")
    parser.add_argument("data", nargs="?", metavar="DATA_DIR", help="default: results/m6 next to this script")
    parser.add_argument("--cost", metavar="FILE", help="print the three cost-bar lines for FILE")
    parser.add_argument("--out", metavar="FILE", help="write the output to FILE instead of stdout")
    try:
        args = parser.parse_args(argv)
        if args.cost is not None and args.data is not None:
            raise Refused("--cost takes no DATA_DIR")
        if args.cost is not None:
            m6_runs = load_cost_runs(Path(args.cost))
            check_sets(m6_runs)
            small = small_rows(DEFAULT_DATA / "baseline-small.json")
            base = load_base(small)
            m6 = {s: [r["usd"] for r in m6_runs if r["set"] == s] for s in SETS}
            ref = {s: [r["usd"] for r in base[s]] for s in ("sm", "bus", "hard")}
            ref["small"] = [r["usd"] for r in small["default"]]
            text = cost_lines(cost_changes(m6, ref))
        else:
            data = load_m6(Path(args.data) if args.data is not None else DEFAULT_DATA)
            text = build_section(data)
    except Refused as e:
        return fail(e)
    except (ValueError, OverflowError, ZeroDivisionError, RecursionError, KeyError, TypeError):
        return fail("cannot compute the report from these inputs")
    try:
        emit(text, args.out)
    except OSError as e:
        return fail(f"{args.out}: cannot write: {e.strerror}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
