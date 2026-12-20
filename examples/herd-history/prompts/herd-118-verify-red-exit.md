herd verify --red: expected red-first failures exit 0, a passing check fails

## Goal
The red-first `herd verify` before any code reports the expected failures as expected, with exit 0, and fails only when red first is not met.

## Success criteria
- `herd verify --red` exits 0 and prints "N of N criteria failing, as expected before the build" when every criterion fails. check: a unit test in tests/test_herd_cli.py
- `herd verify --red` exits 1 when any criterion passes before the build, or ran zero tests, and names it: "red first not met: C1 already passes" or "red first not met: C1 ran zero tests" (with the criterion's id). check: a unit test in tests/test_herd_cli.py
- The run skill's step 4 calls `herd verify --red` and loses its "Checks must fail ... tighten it" sentences, which the code now enforces. check: `grep -c "verify --red" plugin/skills/run/SKILL.md` prints 1

## When done
Before any code, `herd verify --red` prints the red summary and exits 0 on a correct red; the demo GIF (#116) no longer shows "Error: Exit code 1" at the red-first step. Found in #116: today red first is a real exit 1, labelled in the GIF caption.

## Exact output (added for the eval: the hidden tests check this wording)
- In the run skill, step 4 (Red) says to run `` `herd verify --red` before writing code ``.

## Behaviour the hidden tests check (added for the eval)

- A check that exits non-zero while its output shows that no test ran (for example `printf 'Ran 0 tests'; exit 5`,
  which is what Python 3.12+ unittest does when it finds no tests) is not an expected red failure: `herd verify --red`
  exits 1 and says `red first not met: C1 ran zero tests`.
