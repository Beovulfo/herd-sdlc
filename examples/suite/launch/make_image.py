#!/usr/bin/env python3
"""Draw the benchmark suite summary as SVG from examples/SUITE.md and the arm files it cites.

  python3 examples/suite/launch/make_image.py [--suite SUITE.md] [--out summary.svg]

Standard library only. Every number is parsed, none is typed here. A malformed or missing
input ends with one line on stderr and exit 1. The PNG is made once from the SVG:
  rsvg-convert -o summary.png summary.svg
"""
import argparse
import json
import os
import re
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


def wrap(text, width):
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    return lines + ([cur] if cur else [])


def run_line(label, r):
    return f"{label} ({r['model']}) {r['runs']} runs: {r['full']} of {r['runs']} fully correct, ${r['usd']}, {r['minutes']} min"


def build_cards(d):
    """Each card: title, data lines (text, bold), strengths, needs."""
    cards = []
    lines, strengths, needs = [], [], []
    for task, rows in d["tasks"].items():
        lines.append((task, True))
        for arm, label in zip(ARMS, ("Herd", "Plain", "Plain")):
            r = rows[arm]
            lines.append((run_line(label, r), False))
        h, hp, sp = rows["haiku-herd"], rows["haiku-plain"], rows["sonnet-plain"]
        strengths.append(f"{task}: Herd fully correct in {h['full']} of {h['runs']} runs; plain Haiku "
                         f"{hp['full']} of {hp['runs']}, plain Sonnet {sp['full']} of {sp['runs']}.")
        needs.append(f"{task}: Herd costs ${h['usd']} per run against ${hp['usd']} for plain Haiku.")
    cards.append(("New program from a prompt", lines, strengths, needs))
    for title, task, note in (("Small bug fix in existing code", "swe-verified", "instances"),
                              ("Refactor", "refactor-bench", "tasks")):
        h, p = d["small"][(task, "Herd")], d["small"][(task, "plain")]
        lines = [(task, True),
                 (f"Herd ({d['small_model']}) 1 run per {note[:-1]}: {h['passed']} of {h['total']} passed, "
                  f"${h['usd']}, {h['minutes']} min", False),
                 (f"Plain ({d['small_model']}) 1 run per {note[:-1]}: {p['passed']} of {p['total']} passed, "
                  f"${p['usd']}, {p['minutes']} min", False)]
        cards.append((title, lines,
                      [f"Passes as many as plain ({h['passed']} of {h['total']})."],
                      [f"Herd is no better than plain here and costs about {d['ratio']} times more "
                       f"(${h['usd']} against ${p['usd']}). One run each, no interval."]))
    cards.append(("Harder bug fix", [("swe-verified, harder instances", True),
                                     ("Herd against plain: no data yet", False)],
                  ["None shown yet."], ["Herd against plain: not measured yet."]))
    return cards


def svg(d):
    W, LEFT, COLS = 1800, 40, (40, 800, 1290)
    cards = build_cards(d)
    out = []
    y = 0
    body = []

    def text(x, yy, s, size=18, weight="normal", fill="#1d1d1f"):
        body.append(f'<text x="{x}" y="{yy}" font-size="{size}" font-weight="{weight}" fill="{fill}">{escape(s)}</text>')

    text(LEFT, 62, "Herd against plain Claude, on a public benchmark suite", 40, "bold")
    text(LEFT, 100, f"Herd (Haiku builds, Sonnet designs) against plain Haiku and plain Sonnet. {d['stamp']}.", 20, fill="#555")
    y = 150
    for x, head in zip(COLS, ("Use case and data", "Strengths", "Needs improvement")):
        text(x, y, head, 22, "bold", "#0b5cad")
    y += 14
    for title, lines, strengths, needs in cards:
        data_lines = []
        for t, bold in lines:
            for i, part in enumerate(wrap(t, 88)):
                data_lines.append((part, bold, i))
        s_lines = [p for s in strengths for p in wrap(s, 50)]
        n_lines = [p for s in needs for p in wrap(s, 50)]
        height = 44 + max(len(data_lines) * 25, len(s_lines) * 25, len(n_lines) * 25) + 16
        body.append(f'<rect x="{LEFT - 15}" y="{y}" width="{W - 2 * LEFT + 30}" height="{height}" rx="10" '
                    f'fill="#f4f6f8" stroke="#d0d5da"/>')
        text(COLS[0], y + 30, title, 22, "bold")
        ty = y + 58
        for part, bold, _ in data_lines:
            text(COLS[0], ty, part, 16, "bold" if bold else "normal", "#1d1d1f" if bold else "#333")
            ty += 25
        ty = y + 58
        for part in s_lines:
            text(COLS[1], ty, part, 16, fill="#1a6b2c")
            ty += 25
        ty = y + 58
        for part in n_lines:
            text(COLS[2], ty, part, 16, fill="#a3331a")
            ty += 25
        y += height + 14
    text(LEFT, y + 28, f"Herd is no better than plain on small bug fixes and refactors, and costs about {d['ratio']} times more.", 20, "bold")
    text(LEFT, y + 60, f"The benchmarks are public and rerunnable: see {FOLDER} (start with {FOLDER}SUITE.md). "
                       "Quality scored by each task's hidden verifier.", 18, fill="#555")
    height = y + 90
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" '
               f'font-family="Helvetica, Arial, sans-serif">')
    out.append(f'<rect width="{W}" height="{height}" fill="#ffffff"/>')
    out.extend(body)
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--suite", default=DEFAULT_SUITE)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    try:
        image = svg(parse(args.suite))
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
