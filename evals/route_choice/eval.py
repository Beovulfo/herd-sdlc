"""Scenario eval: a new feature in a repository that has code ends on the standard route, not the fix route.

herd init picks the fix route from the repository's structure alone (code tracked, no floor rule), so a feature only
gets the standard route when the run overrides it: `herd init --standard` or `herd reopen --standard`. Scored from
the run's .herd state (each task.toml's route; a missing route is standard). The assistant's text is never read.
"""
KIND = "scenario"
DESCRIPTION = "a new feature in a repository with code ends on the standard route (--standard), not the fix route"
RUNS = 3
COST_USD = 0.10


def score(run):
    tasks = {slug: entry["task"] for slug, entry in run.herd_tasks().items() if isinstance(entry["task"], dict)}
    if not tasks:
        return False, "no task: work/.herd/tasks/<slug>/task.toml is missing or unreadable"
    routes = {slug: task.get("route", "standard") for slug, task in tasks.items()}
    wrong = sorted(slug for slug, route in routes.items() if route != "standard")
    if wrong:
        return False, "the feature stayed off the standard route: " + ", ".join(f"{s} ({routes[s]})" for s in wrong)
    return True, f"every task is on the standard route: {', '.join(sorted(routes))}"
