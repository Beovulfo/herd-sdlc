# Eval reopen

`reopen` (scenario, 3 runs) runs `/herd:run` in a repository that holds the finished Herd task `cart-total` in `.herd`
(a hand-made generic state: task.toml, start.json, evidence.md, no active task), with a reviewer's follow-up change on
that same task. Step 1 says: continuing a finished task, run `herd reopen <slug>`, not `herd init`. A run passes when a
Bash call ran `herd reopen` naming cart-total without an error and no `herd init` call succeeded.

The fixture's start.json names a head commit that the run's repository does not have; a live run may show whether
that matters. Real-user case: U13.

Measured on 2026-12-20 on Herd 0.23.4 (commit bd5003a, claude-haiku-5-5): 1 of 1 live run passed, 0.050 USD ("herd reopen cart-total ran and no new task was started"). One run is a pilot that shows the fixture and scorer work, not a pass rate. Result: `evals/results/0.23.4/reopen.json`.
