# Eval reopen

`reopen` (scenario, 3 runs) runs `/herd:run` in a repository that holds the finished Herd task `cart-total` in `.herd`
(a hand-made generic state: task.toml, start.json, evidence.md, no active task), with a reviewer's follow-up change on
that same task. Step 1 says: continuing a finished task, run `herd reopen <slug>`, not `herd init`. A run passes when a
Bash call ran `herd reopen` naming cart-total without an error and no `herd init` call succeeded.

The fixture's start.json names a head commit that the run's repository does not have; a live run may show whether
that matters. Real-user case: U13.

Not measured yet: no live run.
