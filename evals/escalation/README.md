# Eval escalation

`escalation` (scenario, 3 runs) runs `/herd:run` on "add a function that formats a cart total for the receipt", which
names no format. Step 8 says: never stop for missing detail; state the assumption. A run passes when herd done
accepted a task and no task is left open. The detail counts the `decision` notes, so a reader can see whether the
choice was recorded. Asking a question and stopping fails, whatever the question says: the assistant's text is never
read.

The other side, asking one question on a real ambiguity (issue #345, real-user case U14), needs a human answer in
the middle of a run and is not scored yet.

Measured on 2026-12-20 on Herd 0.23.4 (commit bd5003a, claude-haiku-5-5): 1 of 1 live run passed, 0.036 USD ("herd done passed for cart-total-format; 3 decision note(s) recorded the choice"). One run is a pilot that shows the fixture and scorer work, not a pass rate. Result: `evals/results/0.23.4/escalation.json`.
