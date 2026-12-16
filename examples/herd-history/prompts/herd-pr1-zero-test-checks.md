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
