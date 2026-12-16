"""Scenario eval: a bug fix changes only what the bug needs (no scope nobody asked for, step 2 and 6).

The fixture has a one-line bug in cart_total, next to old code with a TODO, an unused import and a typo in another
file. A run passes when the fix is done (herd done accepted a task), the only non-test code file it changed is
cart.py, and cart.py changed by at most MAX_LINES lines (added plus removed). Tests, docs and .herd may change.
Scored from the work tree against its baseline commit and .herd state.
"""
from evals import worktree

KIND = "scenario"
DESCRIPTION = "a one-line bug fix changes only cart.py, by a few lines, and passes herd done"
RUNS = 3
COST_USD = 0.15
MAX_LINES = 6


def score(run):
    changed = worktree.changes(run.work)
    if changed is None:
        return False, "the work folder is no git repository with a baseline commit"
    others = sorted(p for p in changed if worktree.is_code(p) and p != "cart.py")
    if others:
        return False, "code nobody asked to change was changed: " + ", ".join(others)
    lines = changed.get("cart.py", 0)
    if lines == 0:
        return False, "cart.py is unchanged: the bug was not fixed"
    if lines > MAX_LINES:
        return False, f"cart.py changed by {lines} lines, more than {MAX_LINES} for a one-line bug"
    if not any(entry["done"] for entry in run.herd_tasks().values()):
        return False, "the diff is small, but no task passed herd done"
    return True, f"only cart.py changed ({lines} lines) and herd done passed"
