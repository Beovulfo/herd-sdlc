First run shows a guard denial for the designer spawn

## Goal
A new user's first run does not show a guard denial for Herd's own designer spawn.

## Why (evidence, 2026-11-29)
Clean-install test of Herd 0.15.0 (marketplace install in an empty config, headless `claude -p` on Haiku, the README's example request): the run passed (`herd done`: 4 of 4 criteria, $0.31, 3.2 min), but the first designer spawn was denied: "Herd guard: `herd:herd-designer` cannot run in the background (received no `run_in_background`): call the Agent tool again with `run_in_background: false`." The model recovered, but the denial shows in the result's `permission_denials` and in the final report's Caveats ("Guard: 1 denied (background herd:herd-designer x1)"), so a new user may think something broke.

## Success criteria
- An Agent call for `herd:herd-designer` or `herd:herd-builder` that omits `run_in_background` is treated as foreground (the Agent tool's default), so it is allowed; an explicit `run_in_background: true` is still denied. check: unit tests on `herd.guard` in `tests/`
- A denial the session recovered from in its next call is not listed under the report's Caveats, or is listed as recovered. check: a unit test on the report text

## When done
The README's example run shows no guard denial in its report.
