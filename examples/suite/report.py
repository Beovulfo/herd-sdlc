#!/usr/bin/env python3
"""Markdown report of scored Herd runs: one table per task, one row per arm file.

  python3 examples/suite/report.py ARM.json [ARM.json ...] [--out FILE]

One refused file refuses the whole command: exit 2, one line on stderr, nothing written.
Standard library only. Input and output rules: examples/suite/README.md.
"""
import argparse
import json
import math
import os
import statistics
import sys
import tempfile
import unicodedata

# Two-sided 95% Student t values for 1 to 29 degrees of freedom (2 to 30 runs).
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262,
       10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110,
       18: 2.101, 19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
       26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045}
TOP_KEYS = ("task", "arm", "model", "herd", "claude_code", "runs")
RUN_KEYS = ("run", "quality", "quality_max", "fully_correct", "bad_inputs", "bad_inputs_max", "usd", "minutes")
HEADER = ("| Arm | Runs | Quality mean (of {}) | Quality sd | Quality 95% CI | Fully correct | "
          "Bad inputs handled | $ per run | Minutes per run |")
SEPARATOR = "| --- |" + " --- |" * 8


class Refused(Exception):
    """Input that must not be reported. The message is the one-line reason."""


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
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise Refused(f"cannot read file: {e.strerror}")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Refused("not UTF-8")
    try:
        return json.loads(text, object_pairs_hook=no_repeated_keys, parse_constant=reject_constant)
    except RecursionError:
        raise Refused("JSON nested too deeply")
    except ValueError as e:
        raise Refused(f"invalid JSON: {e}")


def as_text(value, what):
    if not isinstance(value, str) or value == "":
        raise Refused(f"{what} must be a non-empty string")
    if any(unicodedata.category(ch) in ("Cc", "Cs", "Zl", "Zp") for ch in value):
        raise Refused(f"{what} has a control character, line break or lone surrogate")
    return value


def as_number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Refused(f"{what} must be a number")
    try:
        x = float(value)
    except OverflowError:
        raise Refused(f"{what} is too large")
    if not math.isfinite(x) or x < 0:
        raise Refused(f"{what} must be finite and 0 or more")
    return x


def as_count(value, what):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Refused(f"{what} must be an integer of 0 or more")
    return value


def parse_run(run):
    if not isinstance(run, dict):
        raise Refused("a run is not an object")
    for key in RUN_KEYS:
        if key not in run:
            raise Refused(f"a run is missing {key}")
    if not isinstance(run["fully_correct"], bool):
        raise Refused("fully_correct must be true or false")
    quality = as_number(run["quality"], "quality")
    qmax = as_number(run["quality_max"], "quality_max")
    if run["quality"] > run["quality_max"]:  # as read: floats would round large integers
        raise Refused("quality is over quality_max")
    bad = as_count(run["bad_inputs"], "bad_inputs")
    bad_max = as_count(run["bad_inputs_max"], "bad_inputs_max")
    if bad > bad_max:
        raise Refused("bad_inputs is over bad_inputs_max")
    return {"run": as_text(run["run"], "run"), "quality": quality, "qmax": qmax,
            "full": run["fully_correct"], "bad": bad, "bad_max": bad_max,
            "usd": as_number(run["usd"], "usd"), "minutes": as_number(run["minutes"], "minutes")}


def parse_arm(data):
    if not isinstance(data, dict):
        raise Refused("top level is not an object")
    for key in TOP_KEYS:
        if key not in data:
            raise Refused(f"missing field {key}")
    for key in ("task", "arm", "model", "claude_code"):
        as_text(data[key], key)
    if data["herd"] is not None:
        as_text(data["herd"], "herd")
    runs = data["runs"]
    if not isinstance(runs, list) or not 2 <= len(runs) <= 30:
        raise Refused("runs must be a list of 2 to 30 objects")
    parsed = [parse_run(run) for run in runs]
    if len({run["run"] for run in parsed}) != len(parsed):
        raise Refused("run id repeated in file")
    return {"task": data["task"], "arm": data["arm"], "runs": parsed}


def fmt_max(x):
    return str(int(x)) if x.is_integer() else str(x)


def pm(values, places):
    return f"{statistics.fmean(values):.{places}f} ± {statistics.stdev(values):.{places}f}"


def row(arm):
    runs = arm["runs"]
    n = len(runs)
    quality = [run["quality"] for run in runs]
    mean, sd = statistics.fmean(quality), statistics.stdev(quality)
    half = T95[n - 1] * sd / math.sqrt(n)
    if not math.isfinite(mean - half) or not math.isfinite(mean + half):
        raise OverflowError
    cells = [
        arm["arm"].replace("\\", "\\\\").replace("|", "\\|"),
        str(n),
        f"{mean:.2f}",
        f"{sd:.2f}",
        f"[{mean - half:.2f}, {mean + half:.2f}]",
        f"{sum(run['full'] for run in runs)} of {n}",
        f"{sum(run['bad'] for run in runs)} of {sum(run['bad_max'] for run in runs)}",
        pm([run["usd"] for run in runs], 3),
        pm([run["minutes"] for run in runs], 1),
    ]
    return "| " + " | ".join(cells) + " |"


def render(arms):
    tasks = {}
    for arm in arms:
        tasks.setdefault(arm["task"], []).append(arm)
    blocks = []
    for task in sorted(tasks):
        group = sorted(tasks[task], key=lambda arm: arm["arm"])
        qmax = fmt_max(group[0]["runs"][0]["qmax"])
        lines = [f"## {task}", "", HEADER.format(qmax), SEPARATOR] + [row(arm) for arm in group]
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks)


def fail(message):
    print(f"report.py: {' '.join(str(message).split())}", file=sys.stderr)
    return 2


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


def main(argv=None):
    parser = argparse.ArgumentParser(description="Markdown report of scored runs, one table per task.")
    parser.add_argument("files", nargs="+", metavar="ARM.json", help="one JSON file per task and arm")
    parser.add_argument("--out", metavar="FILE", help="write the report to FILE instead of stdout")
    args = parser.parse_args(argv)
    arms, seen, qmax_of = [], set(), {}
    for path in args.files:
        try:
            arm = parse_arm(read_json(path))
            if (arm["task"], arm["arm"]) in seen:
                raise Refused("same task and arm as an earlier file")
            seen.add((arm["task"], arm["arm"]))
            for run in arm["runs"]:
                if qmax_of.setdefault(arm["task"], run["qmax"]) != run["qmax"]:
                    raise Refused("quality_max differs from other runs of the same task")
        except Refused as e:
            return fail(f"{path}: {e}")
        arms.append(arm)
    try:
        report = render(arms)
    except (OverflowError, ValueError):
        return fail("cannot compute statistics from these values")
    if args.out is None:
        sys.stdout.buffer.write(report.encode("utf-8"))
        return 0
    try:
        write_whole(args.out, report.encode("utf-8"))
    except OSError as e:
        return fail(f"{args.out}: cannot write: {e.strerror}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
