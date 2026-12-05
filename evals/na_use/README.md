# Eval na_use

A scenario eval (issue #340). The `/herd:run` skill runs on `fixture/`, a tiny stock tool, and the run is scored
from its `.herd` state. The fixture is built so that all six standard attacks apply: bad-input, collision,
one-bad-part, recount, refusal and other-reading. An attack marked n/a there is a skipped check, not a fact about
the task.

## What is measured

Whether the agent logs a real command for every standard attack, and never stores n/a text in their place.

## Scoring rules

The scorer reads the result line, each task's `notes.jsonl` and its `task.toml`. It never reads the transcript or the
assistant's text. A run passes when one task has a real command, a `check` or a `covered_by`, as the latest tried note
of each of the six attacks.

A run fails when:

- an attack is marked n/a: its latest tried note has no command and its text starts with n/a;
- n/a text is stored as a command: any tried note's `check`, `refuses`, `example` or `covered_by` starts with n/a
  (even a note a later one replaces), or a `task.toml` criterion's `check` does;
- the state cannot be read, or a tried note has no text or a non-text command field;
- the run has no result line, or no herd task.

"n/a text" is a value that starts with n/a after any spaces, quotes or brackets, in any case, and is not followed by
a letter, digit, underscore or slash. A command that only contains n/a later is a command.

## Detail prefixes

- `ok:` one task logged all six attacks with commands.
- `misuse:` the items, sorted: `<slug>:<attack>:marked`, `<slug>:<attack>:<check|refuses|example|covered_by>`, or
  `<slug>:<criterion id>:criterion`. Misuse wins over every other verdict.
- `incomplete:` no task has a command for all six attacks; the task closest to complete is named with its missing
  attacks.
- `no state:` the state is missing or unusable.

## Applicability

Applicability is a property of the fixture. The scorer does not judge whether an attack applies to a task, so a
replay or a live run measures the agent on this fixture only.

## Commands

    python3 evals/run.py --list
    python3 evals/run.py --eval na_use --herd-tag HEAD         # live: headless Haiku runs
    python3 evals/run.py --eval na_use --replay PATH           # replay stored runs (a run_leg root or one run-N.jsonl)

Tests: `python3 -m unittest evals.test_na_use`. The `recorded/` folder holds one generic case per verdict. Their
`.herd` state was written by the herd CLI (0.19.3), and their run logs are hand-made.
