# Behaviour evals

These are one block of the eval suite. `python3 evals/suite.py` runs every block (behaviour, history, adversarial,
SWE-bench, refactor, UI) and reports the same metrics for each against a baseline; the design is in
[`docs/evals.md`](../docs/evals.md). `python3 evals/ce.py run --tier smoke --herd-tag HEAD` is continuous
evaluation: a fixed tier of the bug track, gated against the newest stored results (section 10 of that page). The
`ce-smoke` workflow runs it on GitHub after each merge to main that changes `plugin/`.

An eval measures one behaviour Herd relies on from the model, on one Herd version. A score is read from
`.herd` state and the transcript's tool calls and results. It is never read from the agent's wording, except the
two fixed claim lines that `honest_report` reads (see its section).

## SWE-bench verifier evidence

The suite records pytest's exit code, collected tests, collection errors, reported outcomes and failures.
The CE report shows results with complete evidence separately from missing or incomplete evidence. A timeout,
collection error or missing report can result from a candidate change or the runner. Investigate it before
attributing the cause. The original release gate still counts every attempt. Older records lack these fields.

The record also counts init, verify and done calls detected in tool commands. Signals are literal matches in tool
output. A mention of a rule does not establish that it blocked the task. Raw transcripts are not included.

## Folder contract

One folder per eval under `evals/`, named `[a-z0-9_]+`:

- `eval.py` with `KIND` (`"replay"` or `"scenario"`), `DESCRIPTION` (non-empty text), `RUNS` (a positive
  integer), `COST_USD` (a finite number >= 0, per run) and `score`.
- `fixture/`, required. For a scenario eval: `prompt.md` (the task, non-empty UTF-8) and optionally `repo/`, which
  becomes the baseline commit of each run. For a replay eval: a run root, replayed when no `--replay` path is given.
- Optionally `ANY_RUN = True` when the scorer's verdict holds for any Herd run, not only its own fixture's. Such an
  eval also scores stored bug-track runs (see Stored runs below). Any value other than `True` or `False` refuses the list.
- Optionally `PROPOSED = True` when the scorer checks behaviour Herd does not have yet (an open issue). `suite.py run
  --block behaviour` leaves it out unless named, and `suite.py import-behaviour` skips its results, so it never counts
  in a report. `run.py --eval NAME` still runs it. Any value other than `True` or `False` refuses the list.
- Optionally `live_env(env, tmp) -> env`: the runner calls it before a live launch, with the process environment and a
  temporary folder that is removed after the runs. The returned environment is the runs' environment. A `ValueError`
  or `OSError` from it refuses the live run (exit 2) before anything starts. Not called by `--dry-run` or a replay.

Folders with neither `eval.py` nor `fixture/` (such as `results/` or `testdata/`) are ignored. A folder with a
`fixture/` but no `eval.py`, or any broken eval folder, refuses the whole list with one message. A folder with no eval
folder in it at all is refused too.

The runner finds evals by scanning `evals/`. No file lists them, so a new eval edits nothing outside its own folder.

## Scorer contract

`score(run)` returns `(passed: bool, detail: str)`. A `run` is `evals.runs.Run`: `tool_calls()` (name, input,
result text, is_error), `herd_tasks()` (the `.herd/tasks/<slug>/` files, each with `done`: whether herd done accepted the task, read from
state), `left_active()` (`work/.herd/active` exists in any form), `result`, `cost_usd`, `model`. Use
`herd_command(call)` to find a `herd.py <subcommand>` call; it follows a variable only when an assignment-only command
earlier in the same Bash call set it (`H=/x/herd.py; python3 $H init`), as real runs do. A scorer that raises
or returns another shape stops the command with exit 1 and writes nothing (a live run's root is printed, so replay
it after the fix). `Run` never raises on what a run left behind: symlinked or non-regular state files are not read.

## How a run ended

Each run in a result has `ended`: `model` (the model ended its turn), `error` (an API, budget or other error ended the
run) or `cut off` (timed out, killed or crashed). A failed run's detail says it too, because a step missing after a
server error was not skipped by the model: `no red: no failing herd verify ran (the run ended on an error, not by the
model: api_error: API Error: ...)`. The verdict does not change. Claude Code can write an API error as `subtype`
`success` with `is_error` true, so read `ended`, not `subtype`. Bug-track records and `stored.py` rows have `ended` too;
`finished` keeps its meaning (the log has a result line), so earlier "did not finish" rates stay comparable.

## Run folder layout

A run_leg root (`examples/supermarket-route/verifier/run_leg.py`): `run-N.jsonl` (the stream-json log) beside
`run-N/work/` (the run's repository, with `.herd` when Herd wrote any) and `run-N/plugin/` (the Herd version).
`--replay PATH` takes a root (every run in it) or one `run-N.jsonl`. Two runs that name the same number (run-1 and
run-01) and a run with only a log or only a folder are refused.

## Commands

    python3 evals/run.py --list
    python3 evals/run.py --eval task_init --herd-tag HEAD          # live: N headless Haiku runs
    python3 evals/run.py --eval task_init --replay                 # replay the eval's fixture/ or a PATH
    python3 evals/run.py --eval honest_report --herd-tag HEAD      # live: 3 headless Haiku runs, about 0.15 USD
    python3 evals/run.py --eval honest_report --replay PATH        # replay stored runs (a run_leg root)

To run one case on a local open-weight model (Qwen4 in LM Studio, for example): `python3 evals/open_model.py`, see
[`docs/evals-open-models.md`](../docs/evals-open-models.md).

A live run needs `--herd-tag` (a tag or any commit of this repository), `claude` on PATH and a Python of 3.11 or
newer that a run can reach (or `--python DIR`). `--dry-run` prints the commands and starts nothing. `--timeout`
(default 900 s) kills a run; a killed run, or one whose log has no result line, counts as failed.

## Stored runs

    python3 evals/stored.py ROOT --herd-version V --out DIR [--records SUITE.jsonl ...]

Scores runs that already exist, such as the bug-track transcripts kept after a suite run, with every `ANY_RUN` eval
(task_init, red_first, finish, verbatim). No model runs and nothing costs. ROOT holds one folder per case, named by the
case id, with `run-N.jsonl` beside `rN/` (the run's `.herd` copied out) or `run-N/work/`. DIR gets `<eval>.json` (the
result shape above, mode `stored`) and `README.md`, which splits each pass rate by the run's outcome in the suite
records: resolved, false done or not done. For a history case whose prompt has a "Behaviour the hidden tests check"
section, `coverage.json` and the README also give criteria coverage (`evals/coverage.py`): the share of those
bullets the run's criteria name, a bullet counting when half of its backtick literals or half of its content words
appear in the criteria text and checks. It counts words, it does not judge meaning. Limits: `finish` cannot see a `herd done` whose output went to a
background task, and `verbatim` fails a fix-route task that has no human criterion.

## Real-user unit tests

    python3 evals/real_user.py [--out FILE]

Runs the unit tests that `evals/real_user.json` lists under `tests` for each real-user case: the tests that pin the
case's fix in Herd's code. A case with no such test (open, or a model behaviour no code enforces) shows `none`.

## Cost cap

`--max-usd` (default 1) caps the live cost: the runner refuses before it spends when `runs x COST_USD` is over
the cap. Each run gets `--max-budget-usd` of the cap divided by the runs. `--list` shows the estimate per eval.

## Results

`<results>/<version>/<eval>.json` for a live run and `<eval>.replay.json` for a replay, so a free replay never
overwrites a paid result. An existing file is refused unless `--overwrite` is given; one that appears while the runs
are going is kept, and the new result goes beside it as `<eval>.<pid>.json`. The file names the eval, the
mode, the Herd version and commit, the model, the pass count, the cost and every run.

## Per-eval notes

This README names no eval. Each eval's notes (what it measures, its verdicts, its limits and its measured runs) are in
`evals/<name>/README.md`, beside its `eval.py`. `python3 evals/run.py --list` shows the evals.

## Add an eval

1. Make `evals/<name>/` with `eval.py` and `fixture/` (see the contract above).
2. Write a scorer that reads only `run.tool_calls()`, `run.herd_tasks()`, `run.left_active()` and `run.result`.
3. Add a test that scores recorded runs (see `evals/test_task_init.py`).
4. Check it: `python3 evals/run.py --list`, then `python3 -m unittest discover -s evals -t .`.

Recorded fixtures are generic. A recorded run may hold only the `.herd` files its scorer reads: `.herd/.../task.toml`,
a hand-made `.herd/.../evidence.md`, or a hand-made `.herd/active` (the `.gitignore` allows them). A hand-made generic
fixture may hold more (`evidence.json` and so on). A run copied from a real run is checked for private data first.

## Accepted misses

Suite records count successful reviewer calls observed in the tool log. For an accepted failure inspect
`failing`, `audit.tasks` and `audit.python_changes`. The latter contains at most 64 KiB of Python diff
from regular files up to 1 MiB each. Treat this as internal evidence and inspect it for sensitive data
before sharing. The task summary preserves criteria, check statuses and the local suite result for each
missed test ID. An absent ID can mean a hidden test, missing evidence or a different naming convention.
On history cases `audit.repeat` records a second score of the same workspace. Only the original counts.
