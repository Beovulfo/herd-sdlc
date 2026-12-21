herd detect: use uv run for Python repos with uv.lock

Found on a private research project PR #106 with Herd 0.19.3 (2026-12-04): the added-tests rule ran bare `pytest`, which is not on PATH in a uv project, so it warned "cannot start" instead of running the test file; the repo runs its tests with `uv run pytest`.

## Goal
herd detect prefixes the Python test and lint commands with `uv run` when the repository has a uv.lock, so Herd runs tests the way the repository does.

## Success criteria
- In a repository with pyproject.toml and uv.lock, herd detect names `uv run pytest` as the test command; without uv.lock it stays `pytest`. check: `python3 -m unittest tests.test_herd_detect`

## When done
The added-tests rule runs pytest files in uv projects instead of warning; herd.toml [test] command still overrides.

## Behaviour the hidden tests check (added for the eval)

- uv.lock counts only when it is a regular file: a folder or a broken symlink leaves the command `pytest`.
- uv.lock alone (no pyproject.toml) is not a Python repository: `detect` returns `[]`.
- In a uv repository a bad herd.toml `[test]` setting is still one `herd.toml:` problem line, never `uv run pytest`.
