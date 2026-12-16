Guard misses git push after a subshell or $(...), and --f/--fo for --force

## Goal
The guard denies a denied command after a subshell or a command substitution, and the short spellings git accepts for a denied flag.

Found while killing surviving mutants for #157 (mutation testing). Not fixed there: `plugin/scripts/herd.py` is being changed by the open PR #177.

## Evidence
Run through `python3 plugin/scripts/herd.py guard` with an active task, on origin/main 01b9e5a (0.14.14):

| Command | Real shell | Guard |
| --- | --- | --- |
| `(cd sub); git push` | runs `git push` | allowed |
| `x=$(date); git push --force` | runs `git push --force` | allowed |
| `x="$(echo ")"; git push)"` | runs `git push` inside the substitution | allowed |
| `git clean --f`, `git clean --fo` | git takes both as `--force` (removes files) | allowed |
| `chmod -w .herd/active` | makes the state file read-only | allowed |

Causes:
- `_segments`: `shlex` with `punctuation_chars=True` returns `);` as one token, which is not in `SEPARATORS`, so the command after it joins the previous one.
- `SUBST` (`\$\(([^()]*)\)`) stops at a `)` inside quotes, so the rest of the substitution is not checked.
- `_has`: long flags shorter than 5 characters (`len(a) > 4`) are never prefixes, but git accepts `--f` and `--fo` for `--force`.
- `_written`: `chmod`'s mode is taken as `args[0]` after dropping words that start with `-`, so a mode like `-w` drops the path instead.

## Success criteria
- Each command in the table is denied. check: a test in `tests/test_herd_guard.py` that runs `herd.guard` on each and asserts a deny
- The allowed commands in `ALLOWED` and `tests/test_guard_mutants.py` stay allowed. check: `python3 -m unittest tests.test_herd_guard tests.test_guard_mutants`

## When done
`herd guard` denies the five commands above; the PR names the fix for each cause.
