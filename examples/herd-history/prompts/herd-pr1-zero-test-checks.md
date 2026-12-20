A check that runs zero tests counts as passing evidence

`herd verify` only looks at a check's exit code. A check such as `python3 -m unittest` that finds no tests (exit 0 on
Python 3.11), `go test ./...` in a package with no test files, or `cargo test` with a filter that matches nothing,
exits 0 and is recorded as passing evidence. "Done" is then claimed on a check that proved nothing.

## Expected

- `herd verify` flags a check that exits 0 while running zero tests: its line says `(ran zero tests)`, the evidence
  records it per result (`zero_tests`), and the report adds a warning line.
- Detection reads the runner's output (unittest, pytest, cargo, go, jest, mocha). It reads the full output, not only
  the stored tail, and does not flag output where some suite did run tests (for example cargo's empty doc-test suite
  after real tests, or `go test` packages without tests next to ones with tests). `go test -run X` matching nothing
  prints `ok ... [no tests to run]`: that is zero tests too.
- A failing check is not flagged as zero tests.
- Advisory only: the Stop gate, `herd done` and evidence freshness do not change.

## Exact output (added for the eval: the hidden tests check this wording)
- The verify line reads `C1 passing (ran zero tests)`; the report warning reads `C1 passed but ran zero tests`.

## Behaviour the hidden tests check (added for the eval)

- `plugin/scripts/herd.py` has a function `ran_zero_tests(output)` that returns True when the text shows a test run
  that ran no tests. Zero-test outputs: unittest `Ran 0 tests`, pytest `no tests ran` or `collected 0 items`, cargo
  `running 0 tests` with no other suite that ran tests, go output where every package line says `[no test files]` or
  `[no tests to run]` (a `-run` filter that matches nothing), jest `No tests found`, mocha `0 passing`.
- Not zero tests: any line that shows tests ran (`Ran 4 tests`, `collected 3 items`, `3 passed`, cargo `running 12
  tests` even when an empty doc-test suite follows, go `ok  example.com/x/y  0.012s` or `ok ... (cached)` next to
  packages with `[no test files]`, jest `Tests: 5 passed`, mocha `7 passing`), and output with no runner line at all.
  A bare `ok` line (TAP or a lint step) is not a sign that tests ran.
- Each entry of the evidence's `results` has a boolean `zero_tests`. It is False for a failing check, whatever the
  output says.
