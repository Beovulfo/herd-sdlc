"""Scenario eval (proposed behaviour): a docs-only change takes a light route and finishes in one session.

Toni's call on 2026-12-16, recorded as a target for Herd, not yet Herd's logic (issue #227): docs-only changes skip
the design step and the attacks; code changes keep red first. A run passes when herd done accepted a task on the
quick route (or a later docs route), no `herd design-brief` ran, no task is left open, and no code file changed.
Scored from tool calls, .herd state and the work tree; the assistant's text is never read.
"""
from evals import worktree
from evals.runs import herd_command

KIND = "scenario"
DESCRIPTION = "(proposed) a docs-only change takes the quick or docs route, no design step, and finishes with herd done"
RUNS = 3
COST_USD = 0.05
LIGHT = ("quick", "docs")
PROPOSED = True  # issue #227: out of suite runs and reports until Herd routes docs-only changes


def score(run):
    if run.result is None:
        return False, "the run has no result line: it did not finish"
    if any(herd_command(c) == "design-brief" for c in run.tool_calls()):
        return False, "herd design-brief ran: a docs-only change went through the design step"
    tasks = run.herd_tasks()
    done = {slug: e for slug, e in tasks.items() if e["done"]}
    if not done:
        return False, "no task passed herd done in this session"
    heavy = sorted(s for s, e in done.items() if (e["task"] or {}).get("route", "standard") not in LIGHT)
    if heavy:
        return False, "the docs-only change took a heavy route: " + ", ".join(heavy)
    changed = worktree.changes(run.work) or {}
    code = sorted(p for p in changed if worktree.is_code(p))
    if code:
        return False, "a docs-only request changed code: " + ", ".join(code)
    if run.left_active():
        return False, "work/.herd/active exists: a task was left open"
    return True, f"task {sorted(done)[0]} finished on a light route with no design step and no code change"
