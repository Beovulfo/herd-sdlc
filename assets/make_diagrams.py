#!/usr/bin/env python3
"""Write the README diagrams: assets/workflow{,-dark}.svg and assets/architecture{,-dark}.svg.

Standard library only. Edit the text here and rerun `python3 assets/make_diagrams.py`; do not edit the SVGs.
An optional argument names another folder to write to (the tests compare that copy with the committed one).
"""
import sys
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"

THEMES = {
    "": dict(text="#1f2328", muted="#59636e", card="#ffffff", line="#d0d7de", panel="#f6f8fa", edge="#8c959f",
             step="#e8f5e9", step_line="#2e7d32", step_text="#1b5e20", done="#2e7d32", done_text="#ffffff",
             guard="#fff8c5", guard_line="#d4a72c", guard_text="#7d4e00", chip="#eaeef2", arrow="#57606a"),
    "-dark": dict(text="#e6edf3", muted="#9198a1", card="#161b22", line="#3d444d", panel="#0d1117", edge="#656c76",
                  step="#0f2a1a", step_line="#3fb950", step_text="#7ee787", done="#238636", done_text="#ffffff",
                  guard="#272115", guard_line="#9e6a03", guard_text="#e3b341", chip="#21262d", arrow="#9198a1"),
}


class Svg:
    def __init__(self, w, h, t, title):
        self.t, self.parts = t, []
        self.head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
                     f'role="img" aria-label="{escape(title)}" font-family="{FONT}">\n<title>{escape(title)}</title>\n'
                     f'<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
                     f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{t["arrow"]}"/></marker></defs>\n')

    def rect(self, x, y, w, h, fill, stroke, r=10, dash=False, sw=1.2):
        d = ' stroke-dasharray="6 5"' if dash else ""
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" '
                          f'stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def text(self, x, y, s, size=13, color=None, weight=400, anchor="start"):
        self.parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                          f'fill="{color or self.t["text"]}" text-anchor="{anchor}">{escape(s)}</text>')

    def path(self, d, label=None, lx=0, ly=0):
        self.parts.append(f'<path d="{d}" fill="none" stroke="{self.t["arrow"]}" stroke-width="1.6" '
                          f'marker-end="url(#a)"/>')
        if label:
            self.text(lx, ly, label, 12, self.t["muted"], anchor="middle")

    def card(self, x, y, w, h, title, lines=(), fill=None, stroke=None, color=None, sub=None, center=False):
        self.rect(x, y, w, h, fill or self.t["card"], stroke or self.t["line"])
        cx = x + w / 2 if center else x + 14
        anchor = "middle" if center else "start"
        n = 1 + len(lines)
        top = y + h / 2 - (n - 1) * 9 + 5
        self.text(cx, top, title, 14, color, 600, anchor)
        for i, s in enumerate(lines):
            self.text(cx, top + 18 * (i + 1), s, 12, sub or self.t["muted"], anchor=anchor)

    def chip(self, x, y, s):
        w = 7.0 * len(s) + 20
        self.rect(x, y, w, 24, self.t["chip"], self.t["line"], r=12, sw=1)
        self.text(x + w / 2, y + 16, s, 12, self.t["text"], anchor="middle")
        return w

    def write(self, name):
        (OUT / name).write_text(self.head + "\n".join(self.parts) + "\n</svg>\n")


def workflow(suffix, t):
    s = Svg(1000, 512, t, "How a Herd task runs")
    s.card(20, 18, 300, 74, "You", ["write a goal and success criteria,", "each with a runnable check"])
    s.card(680, 18, 300, 74, "Back to you", ["code and an evidence report; with herd pr,", "a pull request. You review and merge."])
    s.rect(20, 124, 960, 370, t["panel"], t["edge"], r=14, dash=True)
    s.text(150, 152, "herd supervise", 15, weight=700)
    s.text(268, 152, "optional, for unattended runs: it decides done from outside the session", 13, t["muted"])
    x = 56
    for c in ("time and cost limits", "retries from a resume brief", "hidden acceptance tests",
              "no-progress stop"):
        x += s.chip(x, 458, c) + 8
    s.rect(36, 172, 928, 274, t["card"], t["line"], r=12)
    s.text(150, 200, "Coding agent", 15, weight=700)
    s.text(252, 200, "Claude Code or Codex, with the Herd plugin", 13, t["muted"])
    steps = [("herd init", "task, branch,", "risk floor"), ("Criteria", "each with", "a check"),
             ("Plan attacks", "6 ways to", "break it"), ("Red first", "checks fail,", "verify --red"),
             ("Build", "tests first", "then code"), ("Break it", "run attacks,", "herd note"),
             ("herd verify", "every check", "passes"), ("herd done", "suite, rules,", "evidence")]
    w, gap, x0, y0, h = 102, 10, 56, 222, 78
    for i, (a, *b) in enumerate(steps):
        x = x0 + i * (w + gap)
        last = i == len(steps) - 1
        s.card(x, y0, w, h, a, b, t["done"] if last else t["step"], t["step_line"],
               t["done_text"] if last else t["step_text"], t["done_text"] if last else t["muted"], center=True)
        if i:
            s.path(f"M{x - gap + 1} {y0 + h / 2}H{x - 2}")
    bx, vx = x0 + 4 * (w + gap) + w / 2, x0 + 6 * (w + gap) + w / 2
    s.path(f"M{vx} {y0 + h + 2}V{y0 + h + 30}H{bx}V{y0 + h + 4}", "failing: fix, then verify again",
           (bx + vx) / 2, y0 + h + 48)
    s.rect(56, 374, 888, 52, t["guard"], t["guard_line"], r=10)
    s.text(76, 396, "Guard hooks hold the agent to the steps", 14, t["guard_text"], 700)
    s.text(76, 415, "no code before herd init, no edits to Herd's records or to your checks, no edits after done",
           12, t["guard_text"])
    s.path(f"M{x0 + w / 2} 92V{y0 - 2}")
    dx = x0 + 7 * (w + gap) + w / 2
    s.path(f"M{dx} {y0 - 2}V94")
    s.write(f"workflow{suffix}.svg")


def architecture(suffix, t):
    layers = [
        ("You", "", [("Goal and criteria", "each with a check"), ("Hidden acceptance tests", "optional, outside the repo"),
                     ("Review", "evidence and pull request")]),
        ("herd supervise", "optional, outside the session",
         [("Launch", "claude -p or codex exec"), ("Limits", "minutes, cost, tokens"),
          ("Verdict", "Herd's rules + hidden tests"), ("Retry", "from a resume brief")]),
        ("Coding agent + Herd plugin", "Claude Code or Codex",
         [("Run skill", "drives the steps"), ("Subagents", "designer and builder"),
          ("Hooks", "guard, lint, stop record")]),
        ("herd CLI", "Python, standard library",
         [("Commands", "init, verify, done, status, pr"), ("Task records", ".herd/tasks/<slug>/"),
          ("Regression gate", "full suite at herd done")]),
        ("Repository and GitHub", "", [("Working tree", "branch herd/<slug>"), ("Pull request", "evidence as description"),
                                       ("CI", "ready only when green")]),
    ]
    arrows = ["goal, tests", "launches", "runs commands", "checks run in"]
    lh, gap, top = 84, 34, 20
    height = top + len(layers) * lh + (len(layers) - 1) * gap + 20
    s = Svg(1040, height, t, "Herd architecture")
    y_top, y_end = top + lh / 2, height - 20 - lh / 2
    s.path(f"M982 {y_end}H1012V{y_top}H984")
    s.parts.append(f'<text x="1028" y="{(y_top + y_end) / 2}" font-size="12" fill="{t["muted"]}" '
                   f'text-anchor="middle" transform="rotate(-90 1028 {(y_top + y_end) / 2})">'
                   'evidence and pull request back to you</text>')
    for i, (name, note, cards) in enumerate(layers):
        y = top + i * (lh + gap)
        accent = i in (1, 2, 3)
        s.rect(20, y, 960, lh, t["panel"], t["step_line"] if accent else t["edge"], r=14, dash=i == 1)
        s.text(40, y + lh / 2 - (2 if note else -5), name, 15, t["step_text"] if accent else t["text"], 700)
        if note:
            s.text(40, y + lh / 2 + 16, note, 12, t["muted"])
        n, x0, cw = len(cards), 260, 0
        cw = (960 - 240 - 16 - (n - 1) * 12) / n
        for j, (a, b) in enumerate(cards):
            s.card(x0 + j * (cw + 12), y + 12, cw, lh - 24, a, [b], center=True)
        if i < len(arrows):
            s.path(f"M140 {y + lh + 2}V{y + lh + gap - 2}")
            s.text(152, y + lh + gap / 2 + 4, arrows[i], 12, t["muted"])
    s.write(f"architecture{suffix}.svg")


if __name__ == "__main__":
    for suffix, theme in THEMES.items():
        workflow(suffix, theme)
        architecture(suffix, theme)
