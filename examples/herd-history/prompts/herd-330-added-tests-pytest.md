Added-tests rule runs pytest files with the repository's test command

Found on the real project (a private research project PR #106, 2026-12-04): `herd done` refused a correct task with "added test file tests/test_example.py fails (ModuleNotFoundError: No module named 'pytest')". added_tests_failing (#311, Herd 0.19.1) runs each added test file with Herd's own python3 and unittest (RUN_ONE_TEST_FILE in plugin/scripts/herd.py), so every pytest-only repository fails it whatever the code does.

## Goal
The added-tests rule runs an added test file with the repository's own test command, and never refuses because the runner itself cannot start.

## Success criteria
- In a repository whose test command is pytest (herd detect, or herd.toml), `herd done` runs an added pytest file with that command plus the file path, and refuses only when a test in it fails. check: `python3 -m unittest tests.test_added_tests`
- When the runner cannot start (command not found, or the test framework is not importable), `herd done` reports a warning naming the file and the command, and does not refuse. check: `python3 -m unittest tests.test_added_tests`
- unittest-style repositories (this one) keep today's behaviour. check: `python3 -m unittest tests.test_added_tests tests.test_rule_groups`

## When done
a private research project task of PR #106 passes `herd done` with Herd 0.19.3 without bypassing any rule; the CHANGELOG 0.19.3 entry names the bug and its source.

## Exact output (added for the eval: the hidden tests check this wording)
- A refused pytest file is named with the command that ran it, for example `pytest tests/test_bad.py`.

## Behaviour the hidden tests check (added for the eval)

- `added_tests_failing(root, start)` keeps its contract (problem lines). Warnings are printed on stderr, one line per
  file, starting `warning: added test file PATH not run` and naming the command line that was not run.
- The repository's test command is herd.toml `[test] command` when set, else the one `herd detect` reports (a
  `pyproject.toml` means pytest). When one of that command's words is `pytest` (or a path ending in `/pytest`), each added file runs as the command's own words
  plus the file path as one argument (shell-quoted, so `a b;c/test_x.py` stays one argument): `pytest -q -p x` gives
  `-q -p x tests/test_bad.py`. Otherwise the unittest runner of #311 is kept.
- pytest exit codes: 0 or 5 (no tests) pass; 3 or 4 (internal or usage error) warn; any other code refuses, and the
  problem line names the command line, such as `pytest tests/test_bad.py`.
- After a file did not pass (and only then), Herd runs `COMMAND --version`. The runner cannot start when that does
  not exit 0 (not on PATH, a missing wrapper program such as
  `no-such-program run pytest`, a Python without the pytest module, or a runner that exits 1 for everything): the
  file is warned, not refused. With the unittest runner, a file that fails only because `pytest` cannot be imported is
  warned, whatever the import error's message says (a pytest that is not installed, or one
  blocked with `sys.modules['pytest'] = None`); any other missing module still refuses.
- A bad `[test]` setting in herd.toml (the file does not parse, `test` is not a table, no `command`, a command that is
  not a string or is blank, a repeated key) gives exactly one problem line starting `herd.toml:` and runs nothing,
  but only when there are added test files.
