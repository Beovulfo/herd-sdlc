#!/usr/bin/env python3
"""Draw the benchmark suite summary as SVG from the stored arm JSON files.

  python3 examples/suite/launch/make_image.py [--suite SUITE.md] [--hard hard-0.18.1.json]
      [--sonnet hard-sonnet-5840.json] [--out summary.svg]

Standard library only. Every number is parsed from the arm files
(statistics from report.py); SUITE.md only supplies the small-task cost ratio. The bug-fix panel is
read from the harder SWE-bench result files in examples/swe-verified/results. A malformed or missing
input ends with one line on stderr and exit 1. The PNG is made once from the SVG:
  rsvg-convert -o summary.png summary.svg
"""
import argparse
import glob
import json
import os
import re
import statistics
import sys
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SUITE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "SUITE.md")
DEFAULT_OUT = os.path.join(HERE, "summary.svg")
ARMS = ("haiku-herd", "haiku-plain", "sonnet-plain")
FOLDER = "examples/"


class Refused(Exception):
    """The message is the one-line reason."""


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def number(text, what):
    m = re.match(r"^-?\d+(?:\.\d+)?", text)
    if not m or (len(text) > m.end() and not text[m.end():].startswith(" ")):
        raise Refused(f"{what}: not a number: {text!r}")
    return m.group(0)


def of_pair(text, what):
    m = re.fullmatch(r"(\d+) of (\d+)", text)
    if not m:
        raise Refused(f"{what}: expected 'N of M', got {text!r}")
    return int(m.group(1)), int(m.group(2))


def sections(text):
    """{heading: [lines]} for each '## ' section."""
    out, name = {}, None
    for line in text.splitlines():
        if line.startswith("## "):
            name = line[3:].strip()
            if name in out:
                raise Refused(f"section repeated: {name}")
            out[name] = []
        elif name is not None:
            out[name].append(line)
    return out


def parse_arm_table(task, lines):
    rows = {}
    for line in lines:
        c = cells(line) if line.startswith("|") else []
        if len(c) != 9 or c[0] not in ARMS:
            continue
        arm = c[0]
        if arm in rows:
            raise Refused(f"{task}: arm row repeated: {arm}")
        what = f"{task} {arm}"
        n = int(number(c[1], what + " runs"))
        full, full_n = of_pair(c[5], what + " fully correct")
        if full_n != n:
            raise Refused(f"{what}: fully correct total {full_n} is not the run count {n}")
        rows[arm] = {"runs": n, "full": full,
                     "usd": number(c[7].split("±")[0].strip(), what + " $ per run"),
                     "minutes": number(c[8].split("±")[0].strip(), what + " minutes")}
    missing = [a for a in ARMS if a not in rows]
    if missing:
        raise Refused(f"{task}: no row for {', '.join(missing)}")
    return rows


def parse_small_table(lines):
    rows = {}
    for line in lines:
        c = cells(line) if line.startswith("|") else []
        if len(c) != 5 or c[0] in ("Task", "---") or c[1] not in ("Herd", "plain"):
            continue
        task = c[0].split()[0]
        key = (task, c[1])
        if key in rows:
            raise Refused(f"small tasks: row repeated: {task} {c[1]}")
        what = f"{task} {c[1]}"
        passed, total = of_pair(c[2], what + " passed")
        rows[key] = {"passed": passed, "total": total, "usd": number(c[3], what + " $"),
                     "minutes": number(c[4], what + " minutes")}
    for task in ("swe-verified", "refactor-bench"):
        for arm in ("Herd", "plain"):
            if (task, arm) not in rows:
                raise Refused(f"small tasks: no row for {task} {arm}")
    return rows


def parse_tasks(text, secs, suite_path):
    tasks = {}
    dirs = re.findall(r"\[`([^`]+/arms)`\]", text)
    for name, lines in secs.items():
        task = name.split(" (")[0]
        if task not in ("bus-transfer", "supermarket-route"):
            continue
        rows = parse_arm_table(task, lines)
        model_dir = next((d for d in dirs if d.split("/")[0] == task), None)
        if model_dir is None:
            raise Refused(f"{task}: no Data link to its arm files")
        for arm in rows:
            path = os.path.join(os.path.dirname(os.path.abspath(suite_path)), model_dir, f"arm-{arm}.json")
            try:
                with open(path, encoding="utf-8") as f:
                    rows[arm]["model"] = json.load(f)["model"]
            except (OSError, ValueError, KeyError, TypeError) as e:
                raise Refused(f"{task} {arm}: cannot read model from {path}: {e}")
        tasks[task] = rows
    for task in ("bus-transfer", "supermarket-route"):
        if task not in tasks:
            raise Refused(f"no section for {task}")
    return tasks


def parse(suite_path):
    try:
        with open(suite_path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise Refused(f"cannot read {suite_path}: {e.strerror}")
    except UnicodeDecodeError:
        raise Refused(f"{suite_path} is not UTF-8")
    if not text.strip():
        raise Refused(f"{suite_path} is empty")
    secs = sections(text)
    m = re.search(r"Claude Code [\d.]+, Herd [\d.]+, [\d-]+ to [\d-]+", text)
    data = {"tasks": parse_tasks(text, secs, suite_path), "stamp": m.group(0) if m else ""}
    small = next((v for k, v in secs.items() if k.startswith("Bug fixes and refactors")), None)
    if small is None:
        raise Refused("no section 'Bug fixes and refactors'")
    data["small"] = parse_small_table(small)
    body = "\n".join(small)
    m = re.search(r"^(\w+) builder, Herd against plain", body, re.M)
    if not m:
        raise Refused("small tasks: no 'X builder, Herd against plain' line")
    data["small_model"] = m.group(1).lower()
    m = re.search(r"costs about (\d+) times more", body)
    if not m:
        raise Refused("small tasks: no 'costs about N times more' sentence")
    data["ratio"] = m.group(1)
    return data


ARM_STYLE = {"haiku-herd": ("Herd", "#257de0"), "haiku-plain": ("Plain Haiku", "#f47230"),
             "sonnet-plain": ("Plain Sonnet", "#00b894")}
INK, MUTED = "#191919", "#666666"
EXAMPLES = os.path.dirname(os.path.dirname(HERE))


def load_report():
    import importlib.util
    spec = importlib.util.spec_from_file_location("suite_report", os.path.join(os.path.dirname(HERE), "report.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_arms(examples=EXAMPLES):
    """{task: {arm: parsed arm}} for every arm file with 2 or more runs. Other JSON files are skipped."""
    report = load_report()
    paths = sorted(glob.glob(os.path.join(examples, "*", "arms", "*.json"))
                   + glob.glob(os.path.join(examples, "*", "suite", "arms", "*.json")))
    tasks = {}
    for path in paths:
        try:
            data = report.read_json(path)
            if not isinstance(data, dict) or "task" not in data or not isinstance(data.get("runs"), list) \
                    or len(data["runs"]) < 2:
                continue
            arm = report.parse_arm(data)
        except report.Refused as e:
            raise Refused(f"{path}: {e}")
        if arm["arm"] not in ARM_STYLE:
            raise Refused(f"{path}: no colour for arm {arm['arm']}")
        if arm["arm"] in tasks.setdefault(arm["task"], {}):
            raise Refused(f"{path}: same task and arm as an earlier file")
        tasks[arm["task"]][arm["arm"]] = arm
    if not tasks:
        raise Refused(f"no arm files under {examples}")
    return report, tasks


def arm_numbers(report, arm):
    """The strings the image prints for one arm, as report.py computes them."""
    runs = arm["runs"]
    q = [r["quality"] for r in runs]
    return {"quality": report.pm(q, 1), "mean": sum(q) / len(q), "qmax": runs[0]["qmax"],
            "full": f"{sum(r['full'] for r in runs)} of {len(runs)}", "n": len(runs),
            "usd": "$" + report.pm([r["usd"] for r in runs], 3),
            "minutes": report.pm([r["minutes"] for r in runs], 1) + " min"}


HARD_DEFAULT = os.path.join(EXAMPLES, "swe-verified", "results", "hard-0.18.1.json")
SONNET_DEFAULT = os.path.join(EXAMPLES, "swe-verified", "results", "hard-sonnet-5840.json")
ROW_FIELDS = ("name", "instance", "arm", "usd", "result")


def is_resolved(row):
    return "resolved=yes" in row["result"]


def run_index(row, path):
    m = re.search(r"r(\d\d)$", row["name"])
    if not m:
        raise Refused(f"{path}: run name does not end in rNN: {row['name']}")
    return m.group(1)


def read_rows(path):
    """The rows of one results file, checked for shape; a broken file is refused whole."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise Refused(f"cannot read {path}: {e.strerror}")
    except ValueError as e:
        raise Refused(f"{path} is not valid JSON: {e}")
    if not isinstance(data, list):
        raise Refused(f"{path}: expected a list of rows")
    for i, row in enumerate(data):
        if not isinstance(row, dict):
            raise Refused(f"{path}: row {i} is not an object")
        missing = [k for k in ROW_FIELDS if k not in row]
        if missing:
            raise Refused(f"{path}: row {i} lacks {', '.join(missing)}")
        if any(not isinstance(row[k], str) for k in ("name", "instance", "arm", "result")) \
                or isinstance(row["usd"], bool) or not isinstance(row["usd"], (int, float)):
            raise Refused(f"{path}: row {i} has a field of the wrong type")
    names = [r["name"] for r in data]
    repeated = sorted({n for n in names if names.count(n) > 1})
    if repeated:
        raise Refused(f"{path}: run name repeated: {repeated[0]}")
    return data


def hard_panel(hard_path, sonnet_path):
    """Herd and plain Haiku from the 7-instance file; plain Sonnet from its own file.

    Resolved of 7 per run is mean ± sd over run indexes; $ per task is the mean usd per row.
    """
    rows = read_rows(hard_path)
    bad = sorted({r["arm"] for r in rows} - {"herd", "plain"})
    if bad:
        raise Refused(f"{hard_path}: arm {bad[0]} is not herd or plain")
    instances = {r["instance"] for r in rows}
    if len(instances) != 7:
        raise Refused(f"{hard_path}: expected 7 instances, found {len(instances)}")
    panel = {}
    for arm in ("herd", "plain"):
        mine = [r for r in rows if r["arm"] == arm]
        runs = sorted({run_index(r, hard_path) for r in mine})
        if len(runs) < 2:
            raise Refused(f"{hard_path}: {arm} needs 2 or more runs, found {len(runs)}")
        if len(mine) != 7 * len(runs):
            raise Refused(f"{hard_path}: {arm} has {len(mine)} rows, expected 7 per run")
        per_run = [sum(is_resolved(r) for r in mine if run_index(r, hard_path) == k) for k in runs]
        panel[arm] = {"resolved": f"{statistics.fmean(per_run):.1f} ± {statistics.stdev(per_run):.1f}",
                      "usd": f"${statistics.fmean(r['usd'] for r in mine):.3f}"}
    srows = read_rows(sonnet_path)
    insts = {r["instance"] for r in srows}
    if len(insts) != 1:
        raise Refused(f"{sonnet_path}: expected one instance, found {len(insts)}")
    panel["sonnet"] = {"resolved": sum(is_resolved(r) for r in srows), "runs": len(srows),
                       "instance": insts.pop().replace("pytest-dev__", "")}
    return panel


def svg(report, tasks, ratio, panel=None):
    W, X0, X1 = 1180, 230, 560
    body = []

    def text(x, y, s, size=16, weight="normal", fill=INK, anchor="start"):
        body.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
                    f'text-anchor="{anchor}">{escape(s)}</text>')

    text(40, 50, "Herd against plain Claude: every run, mean ± sd", 28, "bold")
    lx = 40
    for arm in ARMS:
        label, colour = ARM_STYLE[arm]
        body.append(f'<circle cx="{lx + 5}" cy="76" r="5" fill="{colour}"/>')
        text(lx + 16, 81, label, 15, fill=MUTED)
        lx += 150
    y = 110
    for task in sorted(tasks):
        group = [tasks[task][a] for a in ARMS if a in tasks[task]]
        nums = {a["arm"]: arm_numbers(report, a) for a in group}
        qmax = group[0]["runs"][0]["qmax"]
        herd = nums.get("haiku-herd")
        head = f"{task}: Herd fully correct in {herd['full']}" if herd else task
        text(40, y, head, 22, "bold")
        y += 28
        for x, h in ((X0, f"Quality, 0 to {report.fmt_max(qmax)}"), (590, "Mean ± sd"), (700, "Fully correct"),
                     (830, "$ per run"), (980, "Minutes"), (1140, "n")):
            text(x, y, h, 14, fill=MUTED, anchor="end" if x == 1140 else "start")
        y += 12
        for arm in group:
            label, colour = ARM_STYLE[arm["arm"]]
            n = nums[arm["arm"]]
            cy = y + 30
            text(40, cy + 5, label, 16, "bold")
            body.append(f'<line x1="{X0}" y1="{cy}" x2="{X1}" y2="{cy}" stroke="#dddddd" stroke-width="1"/>')
            seen = {}
            for r in arm["runs"]:
                k = seen[r["quality"]] = seen.get(r["quality"], 0) + 1
                cx = X0 + (X1 - X0) * r["quality"] / qmax
                dy = ((k - 1) % 5 - 2) * 3
                body.append(f'<circle cx="{cx:.1f}" cy="{cy + dy}" r="5" fill="{colour}" fill-opacity="0.6" '
                            f'stroke="{colour}" stroke-width="1"/>')
            mx = X0 + (X1 - X0) * n["mean"] / qmax
            body.append(f'<line x1="{mx:.1f}" y1="{cy - 14}" x2="{mx:.1f}" y2="{cy + 14}" stroke="{INK}" '
                        f'stroke-width="2"/>')
            text(590, cy + 5, n["quality"], 16, "bold")
            text(700, cy + 5, n["full"])
            text(830, cy + 5, n["usd"])
            text(980, cy + 5, n["minutes"])
            text(1140, cy + 5, str(n["n"]), anchor="end")
            y += 44
        y += 40
    if panel:
        text(40, y, "Harder bug fixes: 7 pytest instances, 3 runs per arm", 22, "bold")
        y += 28
        text(590, y, "Resolved of 7 per run", 14, fill=MUTED)
        text(830, y, "$ per task", 14, fill=MUTED)
        y += 12
        for key, arm in (("herd", "haiku-herd"), ("plain", "haiku-plain")):
            label, colour = ARM_STYLE[arm]
            cy = y + 30
            body.append(f'<rect x="40" y="{cy - 9}" width="12" height="12" fill="{colour}"/>')
            text(60, cy + 5, label, 16, "bold")
            text(590, cy + 5, panel[key]["resolved"], 16, "bold")
            text(830, cy + 5, panel[key]["usd"], 16)
            y += 44
        sonnet = panel["sonnet"]
        text(40, y + 26, f"Plain Sonnet resolved {sonnet['instance']}, which both fail, in "
                         f"{sonnet['resolved']} of {sonnet['runs']} runs.", 14, fill=MUTED)
        y += 60
    short = [f"{ARM_STYLE[a['arm']][0]} {len(a['runs'])}" for t, g in sorted(tasks.items()) for a in g.values()
             if len(a["runs"]) < max(len(b["runs"]) for b in g.values())]
    cav = [f"Small tasks: 1 run each. Herd is no better than plain there, about {ratio} times the cost."]
    cav.append((f"Short arms: {', '.join(short)} runs. " if short else "")
               + "Data is public and rerunnable: examples/SUITE.md.")
    for line in cav:
        text(40, y, line, 15, fill=MUTED)
        y += 24
    height = y + 10
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" '
           f'font-family="Helvetica, Arial, sans-serif">',
           f'<rect width="{W}" height="{height}" fill="#ffffff"/>'] + body + ["</svg>"]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--suite", default=DEFAULT_SUITE)
    ap.add_argument("--hard", default=HARD_DEFAULT)
    ap.add_argument("--sonnet", default=SONNET_DEFAULT)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    try:
        ratio = parse(args.suite)["ratio"]
        panel = hard_panel(args.hard, args.sonnet)
        report, tasks = load_arms()
        image = svg(report, tasks, ratio, panel)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(image)
    except Refused as e:
        print(f"make_image: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"make_image: cannot write {args.out}: {e.strerror}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
