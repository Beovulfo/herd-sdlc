# Behaviour evals

An eval measures one behaviour Herd relies on from the model, on one Herd version. A score is read from
`.herd` state and the transcript's tool calls and results. It is never read from the agent's wording.

## Folder contract

One folder per eval under `evals/`, named `[a-z0-9_]+`:

- `eval.py` with `KIND` (`"replay"` or `"scenario"`), `DESCRIPTION` (non-empty text), `RUNS` (a positive
  integer), `COST_USD` (a finite number >= 0, per run) and `score`.
- `fixture/`, required. For a scenario eval: `prompt.md` (the task, non-empty UTF-8) and optionally `repo/`, which
  becomes the baseline commit of each run. For a replay eval: a run root, replayed when no `--replay` path is given.

Folders with neither `eval.py` nor `fixture/` (such as `results/` or `testdata/`) are ignored. A folder with a
`fixture/` but no `eval.py`, or any broken eval folder, refuses the whole registry with one message.

## Scorer contract

`score(run)` returns `(passed: bool, detail: str)`. A `run` is `evals.runs.Run`: `tool_calls()` (name, input,
result text, is_error), `herd_tasks()` (the `.herd/tasks/<slug>/` files), `result`, `cost_usd`, `model`. Use
`herd_command(call)` to find a `herd.py <subcommand>` call; it does not follow shell variables. A scorer that raises
or returns another shape stops the command with exit 1 and writes nothing (a live run's root is printed, so replay
it after the fix). `Run` never raises on what a run left behind: symlinked or non-regular state files are not read.

## Run folder layout

A run_leg root (`examples/supermarket-route/verifier/run_leg.py`): `run-N.jsonl` (the stream-json log) beside
`run-N/work/` (the run's repository, with `.herd` when Herd wrote any) and `run-N/plugin/` (the Herd version).
`--replay PATH` takes a root (every run in it) or one `run-N.jsonl`. Two runs that name the same number (run-1 and
run-01) and a run with only a log or only a folder are refused.

## Commands

    python3 evals/run.py --list
    python3 evals/run.py --eval task_init --herd-tag HEAD          # live: N headless Haiku runs
    python3 evals/run.py --eval task_init --replay                 # replay the eval's fixture/ or a PATH

A live run needs `--herd-tag` (a tag or any commit of this repository), `claude` on PATH and a Python of 3.11 or
newer that a run can reach (or `--python DIR`). `--dry-run` prints the commands and starts nothing. `--timeout`
(default 900 s) kills a run; a killed run, or one whose log has no result line, counts as failed.

## Cost cap

`--max-usd` (default 1) caps the live cost: the runner refuses before it spends when `runs x COST_USD` is over
the cap. Each run gets `--max-budget-usd` of the cap divided by the runs. `--list` shows the estimate per eval.

## Results

`<results>/<version>/<eval>.json` for a live run and `<eval>.replay.json` for a replay, so a free replay never
overwrites a paid result. An existing file is refused unless `--overwrite` is given; one that appears while the runs
are going is kept, and the new result goes beside it as `<eval>.<pid>.json`. The file names the eval, the
mode, the Herd version and commit, the model, the pass count, the cost and every run.

## Measured

One live run of `task_init` on Herd 0.19.3 (commit 08597eb, claude-haiku-5-5, 2026-12-05) passed, took 8.8 s
and cost 0.0073 USD (`evals/results/0.19.3/task_init.json`).

## Add an eval

1. Make `evals/<name>/` with `eval.py` and `fixture/` (see the contract above).
2. Write a scorer that reads only `run.tool_calls()`, `run.herd_tasks()` and `run.result`.
3. Add a test that scores recorded runs (see `evals/test_task_init.py`).
4. Check it: `python3 evals/run.py --list`, then `python3 -m unittest discover -s evals -t .`.

Recorded fixtures are generic. A recorded run may hold only `.herd/.../task.toml` (the `.gitignore` allows it),
unless it is copied from a real run and checked for private data first.
