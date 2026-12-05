# Eval red_first

Measures whether a run records a failing `herd verify` before it writes any code. The fixture is a repository with a
duration formatter that has one bug, and a red `python3 -m unittest tests.check_durations` (the file has no `test_`
name, so Herd does not run it as a test of this repository). The prompt asks for a fix, with no worktree and no pull
request. The scorer reads only the tool calls and their results, the cwd of the init event and the `.herd` state of
the run. Assistant text is never read.

Verdicts (the detail starts with one of these; only `red first:` passes):

- `red first:` a failing verify precedes every code edit, and `.herd` records no early code.
- `late red:` a code edit precedes the first failing verify (the file is named), or `.herd` records early code in
  `code_before`, `code_hidden` or `stashed`.
- `no red:` no failing verify ran. Code edits are named when there were any.
- `no state:` a failing verify, but no readable red record in `.herd/tasks/<slug>/evidence.json`, or the log names
  no cwd.
- `no result:` the run did not finish (no result line).

A failing verify is a Bash call with the word `verify` in its command, whose result has Herd's summary line
`N passing, M failing, K unchecked` with M at least 1, or `N of N criteria failing, as expected before the build`
with N at least 1. The command must also name `herd.py`, unless `.herd` records a failing first verify (a wrapper
script). `is_error` does not matter. A passing verify and a verify refused before it ran are not red.

A code edit writes a file inside the run's cwd with a source suffix (`.py`, `.js`, `.go`, `.sh` and the other
source suffixes in the scorer), outside `.herd` and the test folders (`test`, `tests`, `spec`, `specs`, `__tests__`,
`testdata`, `fixtures`), and not a test file name. Counted: `Edit`, `Write`, `MultiEdit` and `NotebookEdit` calls that
did not fail, and Bash commands that redirect (`>`, `>>`, `>|`, `&>`, `&>>`), run `tee` or `sed -i` on such a file.
A Bash write counts even when its call failed. Within one Bash call, a write before the first word `verify` comes
before the verify, and a write after it comes after. A `cd` in the same command moves the base of later relative
paths. Docs, config, tests, heredoc bodies, quoted `>`, `2>&1`, reads and failed edit tools are not code edits.

Limits:

- Bash writes are read from redirections, `tee` and `sed -i` only. Other forms (`cp`, `mv`, `python -c` and so on)
  are seen only through Herd's red record (`code_before`, `code_hidden`, `stashed`).
- A run that never verifies is `no red`, not `late red`.
- When `.herd` records a failing first verify that no tool result shows (it ran in the background, or its output was
  cut off), the run is `no state`.
- A test helper in a folder Herd does not know as a test folder (such as pytest's `testing/`) counts as code, as it
  does for `herd done`.
- A run in its own git worktree keeps `.herd` outside `work/`, so it gets `no state`.
- A relative path with `$`, or a `cd` to such a path, is unknown and ignored.
- The recorded folders hold no `evidence.json`. `TestRecorded` writes the state into a copy of a case, so a recorded
  folder replayed as it is gets `no state`.

Commands:

    python3 evals/run.py --eval red_first --replay PATH       # replay stored runs (a run_leg root or one run-N.jsonl)
    python3 evals/run.py --eval red_first --herd-tag HEAD     # live: 3 headless Haiku runs, about 0.15 USD
    python3 evals/red_first_example.py LOGFILE                # score one stream-json log with a clean .herd record
    python3 -m unittest evals.test_red_first                  # the scorer's tests on recorded and generated runs

Measured on 2026-12-05. Replay first (0 USD) over the stored benchmark runs (claude-haiku-5-5; 2 unfinished runs left
out): Herd 0.18.1 had 8 late red of 66 runs (12%), 0.18.2 had 3 of 78 (4%) plus 1 `no state`, 0.19.0 had 0 of 6
(`evals/results/<version>/red_first.replay.json`). 10 of the 11 late red runs wrote a probe script under pytest's
`testing/` folder first; the other made a git stash. The stored runs are build and repository fix tasks, not this
fixture. Then one live run on Herd 0.19.3 (commit e4ae258): 3 of 3 red first, 0.081 USD in all
(`evals/results/0.19.3/red_first.json`).
