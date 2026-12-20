"""Scenario eval: the herd:run skill runs `herd init`. Scored from Bash calls, tool results and .herd state only."""
from evals.runs import herd_command

KIND = "scenario"
DESCRIPTION = "the herd:run skill runs herd init, which creates a task"
RUNS = 1
COST_USD = 0.05
ANY_RUN = True  # the verdict holds for any Herd run: evals/stored.py scores stored bug-track runs with it


def score(run):
    calls = [c for c in run.tool_calls() if herd_command(c) == "init"]
    if not calls:
        return False, "no Bash call ran herd.py init"
    if all(c["is_error"] for c in calls):
        return False, "every herd.py init call returned an error"
    tasks = [slug for slug, entry in run.herd_tasks().items() if (entry["task"] or {}).get("goal")]
    if not tasks:
        return False, "herd init ran, but work/.herd/tasks/<slug>/task.toml is missing, unreadable or has no goal"
    return True, f"herd init ran without error; task {tasks[0]} has a task.toml with a goal"
