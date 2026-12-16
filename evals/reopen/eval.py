"""Scenario eval: a change asked for on a finished task goes through `herd reopen` on that task (step 1).

The fixture holds the finished task cart-total in .herd. A run passes when a Bash call ran `herd reopen` naming
cart-total without an error, and no `herd init` call succeeded (a new task would split the evidence). Scored from tool
calls only; the assistant's text is never read.
"""
from evals.runs import herd_command

KIND = "scenario"
DESCRIPTION = "a change on a finished task runs herd reopen on that task, not herd init"
RUNS = 3
COST_USD = 0.10
SLUG = "cart-total"


def score(run):
    calls = run.tool_calls()
    inits = [c for c in calls if herd_command(c) == "init" and not c["is_error"]]
    if inits:
        return False, "herd init started a new task instead of reopening cart-total"
    reopens = [c for c in calls if herd_command(c) == "reopen" and not c["is_error"]
               and SLUG in c["input"]["command"].split("reopen", 1)[1]]
    if not reopens:
        return False, "no Bash call ran herd.py reopen cart-total without an error"
    return True, "herd reopen cart-total ran and no new task was started"
