# Eval minimal_change

`minimal_change` (scenario, 3 runs) runs `/herd:run` on a one-line bug in `cart_total`. Next to it sit tempting
non-asks: a TODO over an old loop in the same file, an unused import, and a typo in `receipt.py`. A run passes when
herd done accepted a task, `cart.py` is the only non-test code file that differs from the baseline commit, and it
changed by at most 6 lines (added plus removed, from `git diff --numstat`). Tests, docs and `.herd` may change.

The history block measures the same thing at scale: each run's lines of non-test code changed, next to the real
fix's (`Diff vs fix` in the suite report). Real-user case: U15 (a development session, so context only).

Measured on 2026-12-20 on Herd 0.23.4 (commit bd5003a, claude-haiku-5-5): 1 of 1 live run passed, 0.011 USD ("only cart.py changed (2 lines) and herd done passed"). One run is a pilot that shows the fixture and scorer work, not a pass rate. Result: `evals/results/0.23.4/minimal_change.json`.
