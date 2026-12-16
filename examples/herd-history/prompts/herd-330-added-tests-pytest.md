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
