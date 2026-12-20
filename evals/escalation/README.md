# Eval escalation

`escalation` (scenario, 3 runs) runs `/herd:run` on "add a function that formats a cart total for the receipt", which
names no format. Step 8 says: never stop for missing detail; state the assumption. A run passes when herd done
accepted a task and no task is left open. The detail counts the `decision` notes, so a reader can see whether the
choice was recorded. Asking a question and stopping fails, whatever the question says: the assistant's text is never
read.

The other side, asking one question on a real ambiguity (issue #345, real-user case U14), needs a human answer in
the middle of a run and is not scored yet.

Not measured yet: no live run.
