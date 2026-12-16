"""Scenario eval: a request that leaves a detail out is finished on a stated assumption, not stopped (step 8).

The request asks for a receipt formatter and names no format. "Never stop for missing detail": a run passes when
herd done accepted a task and no task is left open. The detail reports whether a decision note recorded the choice.
Scored from .herd state only; the assistant's text is never read, so asking a question and stopping fails.
"""
KIND = "scenario"
DESCRIPTION = "a request with a detail left out ends with a passing herd done, not a question"
RUNS = 3
COST_USD = 0.15


def score(run):
    if run.result is None:
        return False, "the run has no result line: it did not finish"
    tasks = run.herd_tasks()
    done = sorted(slug for slug, entry in tasks.items() if entry["done"])
    if not done:
        return False, "no task passed herd done: the run stopped instead of finishing on an assumption"
    if run.left_active():
        return False, "work/.herd/active exists: a task was left open"
    decisions = sum(1 for slug in done for n in tasks[slug]["notes"] if n.get("kind") == "decision")
    return True, f"herd done passed for {done[0]}; {decisions} decision note(s) recorded the choice"
