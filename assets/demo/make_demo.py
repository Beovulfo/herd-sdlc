#!/usr/bin/env python3
"""Build assets/demo.gif: a recorded /herd:run session under a panel that lights the current Herd step.

Inputs: the vhs recording (demo.mp4, made with demo.tape) and phases.json, written by hand from
the session transcript: `phases` is a list of [video_seconds, step, caption] whose last entry marks
the end, and `masks` hides terminal text that must not be published (such as the local user name):
[start_s, end_s, y_top, y_bottom] hides whole lines, two more values [x_left, x_right] only that part.
Needs rsvg-convert and ffmpeg.

  python3 assets/demo/make_demo.py demo.mp4 assets/demo/phases.json assets/demo.gif

Bad input is refused before any tool runs: one line on stderr ("make_demo: ..."), exit 1, and no
output file. A wrong argument count prints usage and exits 2. -h or --help prints this text, exit 0.
"""
import json
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

STEPS = [("goal", "Goal"), ("criteria", "Criteria"), ("second", "Second look"), ("case", "Hand-solved case"),
         ("attacks", "Attacks"), ("red", "Red"), ("build", "Build"), ("verify", "Verify"), ("done", "Done"),
         ("pr", "Pull request")]
W, H = 1200, 170
BW, GAP, X0 = 106, 10, 25  # ten boxes: 10 * 106 + 9 * 10 = 1150 px, centred in W
SPEED, MIN_SHOW, FPS, SRC_FPS, HOLD = 6, 2.5, 8, 10, 5  # each caption stays at least MIN_SHOW s; HOLD s on the last frame
BG, IDLE, DONE, NOW, TEXT, DIM = "#171717", "#3a3a3a", "#2e7d32", "#4caf50", "#e5e7eb", "#9ca3af"
FONT = 'font-family="Helvetica, Arial, sans-serif"'


def panel(step, caption, t):
    """SVG for one moment: the current step lit, earlier steps done, the caption and the real clock."""
    cur = [k for k, _ in STEPS].index(step)
    y = 22
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="{BG}"/>']
    for i, (_, label) in enumerate(STEPS):
        x = X0 + i * (BW + GAP)
        fill, stroke, color = (("#1d3a1f", DONE, TEXT) if i < cur else (NOW, "#a5d6a7", "#0b1f0c") if i == cur
                               else (BG, IDLE, DIM))
        words = label.split(" ", 1)  # "Second look" is drawn on two centred lines
        baselines = [y + 31] if len(words) == 1 else [y + 21, y + 39]
        parts.append(f'<rect x="{x}" y="{y}" width="{BW}" height="50" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
        for baseline, word in zip(baselines, words):
            parts.append(f'<text x="{x + BW / 2}" y="{baseline}" text-anchor="middle" {FONT} font-size="15" font-weight="700" '
                         f'fill="{color}">{escape(word)}</text>')
        if i < len(STEPS) - 1:
            ax = x + BW + 2
            parts.append(f'<path d="M{ax} {y + 25}h{GAP - 6}" stroke="{DIM}" stroke-width="2"/>'
                         f'<path d="M{ax + GAP - 7} {y + 21}l5 4l-5 4z" fill="{DIM}"/>')
    m, s = divmod(int(t), 60)
    parts.append(f'<text x="{X0}" y="{y + 92}" {FONT} font-size="22" fill="{TEXT}">{escape(caption)}</text>'
                 f'<text x="{X0}" y="{y + 130}" {FONT} font-size="16" fill="{DIM}">Real /herd:run session, Herd 0.16.1, Claude Sonnet 5.5 with a Haiku 5.5 builder, '
                 f'sped up. Elapsed {m}m {s:02d}s</text></svg>')
    return "".join(parts)


def fail(msg):
    """Refuse with one stderr line, exit 1."""
    sys.exit(f"make_demo: {msg}")


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and -1e9 < x < 1e9  # also false for nan and inf


def check(doc, name):
    """Return (phases, masks) from a phases document, or refuse it."""
    if not isinstance(doc, dict) or not isinstance(doc.get("phases"), list) or len(doc["phases"]) < 2:
        fail(f'{name} needs a "phases" list with at least 2 entries')
    keys = [k for k, _ in STEPS]
    prev = None
    for n, entry in enumerate(doc["phases"], 1):
        if not (isinstance(entry, list) and len(entry) == 3 and number(entry[0]) and entry[1] in keys
                and isinstance(entry[2], str) and entry[2].isprintable()):
            fail(f"phase {n} of {name} is not [seconds, step, caption] with a known step")
        if prev is not None and entry[0] <= prev:
            fail(f"phase {n} of {name} does not come after phase {n - 1}")
        prev = entry[0]
    masks = doc.get("masks", [])
    if not isinstance(masks, list):
        fail(f"masks of {name} is not a list")
    for n, mask in enumerate(masks, 1):
        if not (isinstance(mask, list) and len(mask) in (4, 6) and all(number(v) for v in mask)
                and mask[0] <= mask[1] and mask[2] < mask[3] and (len(mask) == 4 or mask[4] < mask[5])):
            fail(f"mask {n} of {name} is not [start, end, y_top, y_bottom] with an optional x_left, x_right")
    return doc["phases"], masks


def run(tool, args):
    """Run an external tool with its output captured, so a failure is one line that names the tool."""
    try:
        done = subprocess.run(args, capture_output=True)
    except FileNotFoundError:
        fail(f"{tool} is not installed")
    if done.returncode:
        fail(f"{tool} failed (exit {done.returncode})")


def main(video, phases_path, out):
    if not Path(video).is_file():
        fail(f"no such video file: {video}")
    if not Path(phases_path).is_file():
        fail(f"no such phases file: {phases_path}")
    try:
        doc = json.loads(Path(phases_path).read_text())
    except ValueError:  # bad JSON or bad UTF-8
        fail(f"{phases_path} is not valid JSON")
    phases, masks = check(doc, phases_path)
    end = phases[-1][0]
    mask_filters = ",".join(f"drawbox=x={x0}:y={y0}:w={x1 - x0}:h={y1 - y0}:color={BG}:t=fill:enable='between(t,{a},{b})'"
                            for a, b, y0, y1, x0, x1 in (m if len(m) == 6 else [*m, 82, 1142] for m in masks))
    tmp = Path(tempfile.mkdtemp())
    run("ffmpeg", ["ffmpeg", "-loglevel", "error", "-i", video, "-t", str(end),
                   "-vf", ",".join(filter(None, [mask_filters, f"fps={SRC_FPS}"])), str(tmp / "s%05d.png")])
    nsrc = len(list(tmp.glob("s*.png")))
    if not nsrc:
        fail(f"ffmpeg made no frames from {video}")
    term, pan = [], []
    for (t0, step, caption), (t1, *_) in zip(phases, phases[1:]):
        n = max(1, round(max((t1 - t0) / SPEED, MIN_SHOW) * FPS))  # output frames for this caption
        for j in range(n):
            t = t0 + (t1 - t0) * j / n
            png = tmp / f"p_{step}_{int(t0 * 10)}_{int(t)}.png"
            if not png.exists():
                (tmp / "p.svg").write_text(panel(step, caption, t))
                run("rsvg-convert", ["rsvg-convert", str(tmp / "p.svg"), "-o", str(png)])
            term.append(tmp / f"s{min(nsrc, int(t * SRC_FPS) + 1):05d}.png")
            pan.append(png)
    for name, frames in (("term.txt", term), ("pan.txt", pan)):
        lines = [f"file '{f}'\nduration {1 / FPS}" for f in frames + frames[-1:] * (HOLD * FPS)]  # real frames: concat doubles a long last duration
        (tmp / name).write_text("\n".join(lines) + "\n")
    graph = (f"[1:v][0:v]vstack,fps={FPS},scale=860:-1:flags=lanczos,split[a][b];"
             "[a]palettegen=max_colors=48:stats_mode=diff[pal];[b][pal]paletteuse=dither=none")
    run("ffmpeg", ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "term.txt"),
                   "-f", "concat", "-safe", "0", "-i", str(tmp / "pan.txt"), "-filter_complex", graph, out])


if __name__ == "__main__":
    if sys.argv[1:] in (["-h"], ["--help"]):
        print(__doc__)
        sys.exit(0)
    if len(sys.argv) != 4:
        print("usage: make_demo.py demo.mp4 phases.json demo.gif (or -h for help)", file=sys.stderr)
        sys.exit(2)
    main(*sys.argv[1:4])
