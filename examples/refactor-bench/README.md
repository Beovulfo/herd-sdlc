# refactor-bench

Six tasks from [RefactorBench](https://github.com/microsoft/RefactorBench) (archived), flask_refactor only, issue 262.
Each task is a refactor of the flask repository. A work is scored twice:

- **structure**: the task's AST test, RefactorBench's own and unchanged. It passes when the test runs at least one
  test and every test passes.
- **behaviour**: the work's own flask suite. It passes when it exits 0 and every test file keeps at least as many
  passed tests as on the untouched base. Renamed tests are fine; deleted or skipped ones are not.

The six ids are `add-log-parameter-get-debug-flag`, `add-log-parameter-get-flashed-messages`,
`debughelpers-to-helpers.py`, `rename-send-from-directory`, `render-template-str` and `stream-template-str`.

## Licence and what is in this folder

RefactorBench's LICENSE lists a licence per project. The flask project in it is under the BSD License. The task
texts, the AST tests and the flask source are RefactorBench's and stay in the cache only. Nothing from RefactorBench
is copied into this repository; `instances.json` holds the base prompt text of each task, as the issue asks.

- `instances.json`: the six ids, the snapshot commit (`base_commit`), the prompt text, Python 3.12 and the pinned
  requirements.
- `prefetch.py`: fills the cache. Standard library only.
- `refactor_verify.py`: scores one work. Standard library only.
- `verifier/refactor_scoring.py`: the scoring code, listed as hidden in `run_leg.py`.
- `test_refactor.py`: the tests.

## Setup

Needs git and uv on PATH, and macOS arm64 (the only platform checked). uv fetches Python 3.12 if needed.

    python3 examples/refactor-bench/prefetch.py

This fills `$HERD_BENCH_CACHE/refactor-bench` (default `~/.cache/herd-bench/refactor-bench`): a clone of
RefactorBench at the pinned commit `210b2d15a373ad265aa721f70199c9962d7de069`, one one-commit snapshot per id
(`ID/`), a shared venv (`_venv/`) and, per id, the AST test and the base counts (`_data/ID/`). It is the only
network step. A ready id is skipped on a rerun. A failed step prints the id and exits 1.

## Score a work

    python3 examples/refactor-bench/refactor_verify.py RUN_WORK ID

RUN_WORK is a folder with `src/flask` and `tests`: a run's `work` folder (edits committed, uncommitted or untracked
all count) or any checkout of the base. It is copied and never changed. The output is one line, for example:

    python3 examples/refactor-bench/refactor_verify.py ~/.cache/herd-bench/refactor-bench/stream-template-str stream-template-str
    structure=fail behaviour=pass

That is the untouched base for `stream-template-str`. Reasons for a fail go to stderr. A refusal (wrong arguments,
an unknown id, a RUN_WORK without `src/flask` or `tests`, or an incomplete cache) exits 2 with one line on stderr.

## Run a model on it

`run_leg.py` takes the prompt from `--prompt`, because `instances.json` holds the text itself:

    python3 examples/supermarket-route/verifier/run_leg.py --name refactor-NAME --runs 6 --model claude-haiku-5-5 \
      --task refactor-bench --instance ID \
      --prompt ~/.cache/herd-bench/refactor-bench/_upstream/problems/base_problems/flask_refactor/ID-task.txt

Then score each finished run with `refactor_verify.py <root>/run-N/work ID` and audit it with `leak_audit.py`,
as `run_leg.py` prints. No model run is recorded in this folder.

## Tests

    cd examples/refactor-bench
    python3 -m unittest test_refactor                        # cache tests skip without a filled cache
    REFACTOR_REQUIRE_CACHE=1 python3 -m unittest test_refactor   # cache tests fail without one

With the cache filled the module takes about two minutes. CI runs none of the cache tests.

## Limits

- The structure check is RefactorBench's AST test, unchanged. It checks names and text. The
  `debughelpers-to-helpers.py` test demands exact import lines in `helpers.py`, so a sound refactor can score
  `structure=fail`.
- The behaviour check runs the work's own tests. Weakened assertions and dummy replacement tests are not detected.
- Agent code runs on the host, without a container.
- The base flask is installed without an editable link, only so that its package metadata exists; the work's
  `src` comes first on `PYTHONPATH`.
