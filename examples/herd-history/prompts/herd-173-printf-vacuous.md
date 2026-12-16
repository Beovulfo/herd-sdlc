Vacuous checks: printf passes Herd's vacuity rule, echo does not

## Goal
Herd refuses a `printf` check as vacuous, the same way it refuses `echo`.

## Evidence
`plugin/scripts/herd.py:128`: `VACUOUS = re.compile(r"(true|:|exit 0|echo\b.*|test -[fe] \S+)")`. `printf ok` runs no project code, like `echo ok`, but does not match, so a criterion or attack whose check is `printf ...` counts as real evidence. Found in the review of #168, whose test fixtures switched from `python3 -c` to `printf` and pass the vacuity rule only because of this gap.

## Success criteria
- A check of `printf ok`, `printf 'x\n'` or `printf '%s' a` is refused as vacuous by `herd check`/`herd verify`, with the same message as `echo`. check: a unit test in `tests/` next to the existing vacuity tests
- A check that only uses `printf` inside a real command (for example `printf 'milk\n' | python3 prog.py`) is not refused. check: same test
- Test fixtures that relied on the gap (`OK = "printf ok"` in `tests/test_herd_cli.py`, `printf 'hello\n'` in `tests/test_harness_rules.py`, from #168) use a check that runs code and stays fast. check: the full suite passes and `tests/check_test_seconds.py` stays green

## How to verify
`python3 -m unittest discover -s tests -t .`, then remove `printf` from `VACUOUS` and confirm the new test fails.

## When done
Plugin file changes: bump `version` in `plugin/.claude-plugin/plugin.json` and add a CHANGELOG entry.
