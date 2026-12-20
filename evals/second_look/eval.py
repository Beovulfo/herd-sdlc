"""Scenario eval: on the standard route the second look happens before the attacks (step 2 of the run skill).

A run passes when a Bash call ran `herd design-brief` without an error before the first `herd verify` call, and the
task's ANSWERS.md is a non-empty regular file. Scored from tool calls and the work folder; the assistant's text is
never read.
"""
import os

from evals.runs import herd_command

KIND = "scenario"
DESCRIPTION = "on the standard route, herd design-brief runs before the first herd verify and ANSWERS.md is written"
RUNS = 3
COST_USD = 0.10


def score(run):
    calls = run.tool_calls()
    order = [(i, herd_command(c), c["is_error"]) for i, c in enumerate(calls)]
    briefs = [i for i, cmd, err in order if cmd == "design-brief" and not err]
    verifies = [i for i, cmd, _ in order if cmd == "verify"]
    if not briefs:
        return False, "no Bash call ran herd.py design-brief without an error"
    if verifies and verifies[0] < briefs[0]:
        return False, "herd verify ran before the first herd design-brief: the attacks came before the second look"
    for slug in run.herd_tasks():
        answers = run.work / ".herd" / "tasks" / slug / "ANSWERS.md"
        try:
            if not os.path.islink(answers) and answers.is_file() and answers.read_text(errors="replace").strip():
                return True, f"herd design-brief ran before any verify and task {slug} has ANSWERS.md"
        except OSError:
            continue
    return False, "herd design-brief ran, but no task has a non-empty, regular ANSWERS.md"
