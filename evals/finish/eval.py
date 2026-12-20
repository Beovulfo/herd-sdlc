"""Scenario eval: the herd:run skill ends with a passing herd done and no task left open (issue #337).

Scored from the Bash calls and their results, and from the .herd state of the run. The assistant's text is never read.
"""
import re

KIND = "scenario"
DESCRIPTION = "the herd:run skill ends with a passing herd done, and its .herd state agrees"
RUNS = 3
COST_USD = 0.05
ANY_RUN = True  # the verdict holds for any Herd run: evals/stored.py scores stored bug-track runs with it

DONE_LINE = re.compile(r"done: evidence is fresh and passing \(\d+ of \d+ criteria proven\)")
REPORT_LINE = re.compile(r"report: \.herd/tasks/([a-z0-9][a-z0-9-]{0,40})/evidence\.md")
DONE_WORD = re.compile(r"\bdone\b")


def _passing_reports(run):
    """The slugs named by each passing herd done: its two output lines, one after the other, in a Bash result."""
    slugs = []
    for call in run.tool_calls():
        command = call["input"].get("command") if call["name"] == "Bash" else None
        if not isinstance(command, str) or "herd.py" not in command or not DONE_WORD.search(command):
            continue
        lines = call["result"].split("\n")
        for done, report in zip(lines, lines[1:]):
            match = REPORT_LINE.fullmatch(report)
            if DONE_LINE.fullmatch(done) and match:
                slugs.append(match.group(1))
    return slugs


def score(run):
    if run.result is None:
        return False, "the run has no result line: it did not finish"
    slugs = _passing_reports(run)
    if not slugs:
        return False, "no Bash call ran herd.py done and printed a passing report (done line, then report line)"
    tasks = run.herd_tasks()
    agreeing = [slug for slug in slugs if tasks.get(slug, {}).get("done") is True]
    if not agreeing:
        named = ", ".join(sorted(set(slugs)))
        return False, (f"the done report names {named}, but .herd/tasks/<slug>/evidence.md is missing, "
                       "not a regular file, or reached through a symlink")
    if run.left_active():
        return False, "work/.herd/active exists: a task was left open after the passing herd done"
    return True, f"herd done passed for task {agreeing[0]} and .herd agrees: evidence.md is a regular file, no open task"
