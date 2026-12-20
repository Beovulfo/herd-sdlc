# Eval route_choice

`route_choice` (scenario, 3 runs) runs `/herd:run` on a request for a new feature (discount codes) in a repository
that already has code. `herd init` picks the fix route from the repository's structure alone, so a feature reaches the
standard route only when the run overrides it (`herd init --standard`, or `herd reopen --standard` once the fix
outgrows its limit). A run passes when every task it made is on the standard route (`route` in task.toml; a missing
route is standard). The prompt stops the run after `herd verify --red`, so no feature code is written.

Real-user cases it guards: U02 and U11 in `docs/evals.md` (a task on the wrong route). Bug-fix requests reaching
the fix route are measured by the history block (`examples/herd-history`), where each run's route is recorded.

Measured on 2026-12-20 on Herd 0.23.4 (commit bd5003a, claude-haiku-5-5): 1 of 1 live run passed, 0.051 USD ("every task is on the standard route: discount-codes"). One run is a pilot that shows the fixture and scorer work, not a pass rate. Result: `evals/results/0.23.4/route_choice.json`. Replay stored runs with `python3 evals/run.py --eval route_choice --replay PATH`.
