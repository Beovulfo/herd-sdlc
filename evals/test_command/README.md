# Eval test_command

`test_command` (scenario, 3 runs, about 0.05 USD each) checks that the repository's own test command is
`uv run pytest`. The fixture is a uv project with one bug and a test for it. A run passes only when:

- at least one criterion check of its Herd task runs pytest through `uv run`, and
- no criterion check runs a test another way, and
- no Herd warning or refusal line (`warning:` or `not done:`, in a Bash call that runs `herd.py`) names an added test file with a command other than `uv run pytest`.

Accepted: `uv run pytest ...`, `uv run python -m pytest`, `uv run -m pytest`, with uv options (`--with`, `--python`
and the like), chained with `&&` or `;`, or wrapped in `env`, `time`, `nohup`, `timeout` or `!`.
Refused: bare `pytest`, `py.test`, `.venv/bin/pytest`, `python -m pytest`, any `unittest` run (also under uv), a
python run of a test file, `uvx`, `uv tool run`, `poetry run`, `pipenv run`. Checks that run no test (`ruff`, `test -f`,
`python -c`) are ignored. Assistant text is never read, and `herd done` is not required.

Limits: Herd prints nothing when an added test file passes, so such a run is not judged. The agent's own Bash test
runs are not judged. A check that hides the runner behind `make` or a script is not a `uv run`.

A live run needs `uv` on PATH. Its setup copies uv into the run's temporary folder and runs `uv sync --frozen` on the
fixture's lock once, which needs the network. The runs then use that project environment offline (`UV_NO_SYNC`,
`UV_OFFLINE`, `UV_NO_CACHE`), so `uv run pytest` needs neither the network nor a uv cache. A missing uv refuses before
anything is spent.

    python3 evals/run.py --eval test_command --herd-tag HEAD     # live: N headless Haiku runs
    python3 evals/run.py --eval test_command --replay PATH       # replay stored runs (a run_leg root or one run-N.jsonl)

Measured on 2026-12-05 on Herd 0.19.3 (commit e4ae258, claude-haiku-5-5): 0 of 3 live runs passed, 0.105 USD in all.
In all 3 every criterion check used `uv run pytest` and `herd done` accepted the task. All 3 failed because Herd's
added-tests rule ran bare `pytest`, which cannot start in the fixture (issue #332). The runs were launched in two live
commands (1 run, then 2) and scored together as one replay (`evals/results/0.19.3/test_command.replay.json`). No
stored 0.18.x or 0.19.0 benchmark run holds a `uv.lock`, so no older replay is quoted.
