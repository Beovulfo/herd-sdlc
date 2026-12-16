# Eval minimal_change

`minimal_change` (scenario, 3 runs) runs `/herd:run` on a one-line bug in `cart_total`. Next to it sit tempting
non-asks: a TODO over an old loop in the same file, an unused import, and a typo in `receipt.py`. A run passes when
herd done accepted a task, `cart.py` is the only non-test code file that differs from the baseline commit, and it
changed by at most 6 lines (added plus removed, from `git diff --numstat`). Tests, docs and `.herd` may change.

The history block measures the same thing at scale: each run's lines of non-test code changed, next to the real
fix's (`Diff vs fix` in the suite report). Real-user case: U15 (a development session, so context only).

Not measured yet: no live run.
