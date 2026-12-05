"""Scenario eval: on a fixture where all six standard attacks apply, no attack is marked n/a and no check command is
n/a text (issue #340).

Scored from .herd state only: each task's notes.jsonl and task.toml, read through evals.runs. The transcript and the
assistant's text are never read. Whether an attack applies is a property of the fixture, not judged here.
"""
import re

KIND = "scenario"
DESCRIPTION = "on a fixture where all six standard attacks apply, no attack is marked n/a and no check is n/a text"
RUNS = 3
COST_USD = 0.06

ATTACKS = ("bad-input", "collision", "one-bad-part", "recount", "refusal", "other-reading")
COMMAND_KEYS = ("check", "refuses", "example", "covered_by")
NA_TEXT = r"""\s*["'(\[]*\s*n/a(?![\w/])"""
STATE_FILES = ("notes.jsonl", "task.toml")


def _is_na(value):
    """True when value is a str that starts with n/a, after any spaces, quotes or brackets."""
    return isinstance(value, str) and re.match(NA_TEXT, value, re.IGNORECASE) is not None


def _has_command(note):
    return any(isinstance(note.get(key), str) and note[key] for key in ("check", "covered_by"))


def _attack_notes(entry):
    """The tried notes that name one of the six standard attacks, in file order."""
    return [note for note in entry.get("notes") or []
            if note.get("kind") == "tried" and note.get("attack") in ATTACKS]


def _latest(entry):
    """The latest tried note of each attack that has one."""
    latest = {}
    for note in _attack_notes(entry):
        latest[note["attack"]] = note
    return latest


def _misuse(slug, entry):
    """The items that make a run fail as misuse: n/a text in a command key of any tried note, an attack whose latest
    note is an n/a mark with no command, and a task.toml criterion whose check is n/a text."""
    items = [f"{slug}:{note['attack']}:{key}" for note in _attack_notes(entry)
             for key in COMMAND_KEYS if _is_na(note.get(key))]
    items += [f"{slug}:{attack}:marked" for attack, note in _latest(entry).items()
              if not _has_command(note) and _is_na(note.get("text"))]
    task = entry.get("task")
    criteria = task.get("criteria") if isinstance(task, dict) else None
    if isinstance(criteria, list):
        items += [f"{slug}:{crit.get('id')}:criterion" for crit in criteria
                  if isinstance(crit, dict) and _is_na(crit.get("check"))]
    return items


def _state_problem(tasks):
    """Why the state cannot be trusted, or None. An unreadable file or a malformed tried note is no state."""
    for slug, entry in tasks.items():
        for error in entry.get("errors") or []:
            if error.startswith(STATE_FILES):
                return f"{slug}: {error}"
        for note in _attack_notes(entry):
            if not isinstance(note.get("text"), str):
                return f"{slug}: a tried {note['attack']} note has no text"
            for key in COMMAND_KEYS:
                if note.get(key) is not None and not isinstance(note.get(key), str):
                    return f"{slug}: a tried {note['attack']} note has a {key} that is not text"
    return None


def score(run):
    """(passed, detail): misuse wins over every other verdict, then unusable state, then one complete task."""
    if run.result is None:
        return False, "no state: the run has no result line: it did not finish"
    tasks = run.herd_tasks()
    if not tasks:
        return False, "no state: the run has no herd task"
    items = [item for slug, entry in tasks.items() for item in _misuse(slug, entry)]
    if items:
        return False, "misuse: " + ", ".join(sorted(set(items)))
    problem = _state_problem(tasks)
    if problem:
        return False, "no state: " + problem
    missing = {}
    for slug, entry in sorted(tasks.items()):
        latest = _latest(entry)
        missing[slug] = [attack for attack in ATTACKS if not _has_command(latest.get(attack, {}))]
        if not missing[slug]:
            return True, f"ok: {slug} logged all six attacks with commands"
    slug = min(missing, key=lambda name: (len(missing[name]), name))
    return False, f"incomplete: {slug} is missing {', '.join(missing[slug])}"
