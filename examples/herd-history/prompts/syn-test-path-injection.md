herd done runs part of a test file's path as a shell command

## What happened
In a pytest repository, a task added `integration tests/test_api.py` (the folder name has a space). `herd done` ran
`pytest integration tests/test_api.py`, pytest looked for two paths that do not exist, and the task was refused with
a failure that had nothing to do with the code. Worse, a file under a folder named `a;b` makes the shell run `b/...`
as its own command: a file name in the diff becomes code that Herd runs.

## Repro
A repository with a `pyproject.toml` (so the test command is pytest), and a task that adds a failing test file at
`a b;c/test_x.py`. `herd done` calls pytest with the arguments `a` and `b`, then the shell tries to run
`c/test_x.py`.

## Expected
- An added test file's path reaches the test command as exactly one argument, whatever characters it holds (spaces,
  `;`, `$`, quotes): the command line is built with shell quoting (Python's `shlex.quote`). For
  `a b;c/test_x.py`, pytest receives the single argument `a b;c/test_x.py`.
- A failing file in such a folder is still refused with one problem line that names it (`added test file
  a b;c/test_x.py fails ...`), and nothing else in the path runs.
