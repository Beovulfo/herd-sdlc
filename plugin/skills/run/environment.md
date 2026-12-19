# Customer environment

The customer's repository defines its prerequisites; the execution platform provisions them.
Never install project dependencies, launch a Dev Container or start services just to satisfy
Herd preflight. Run `herd preflight` in the task's actual checkout after intake, before
writing criteria or continuing a reopened task. It reports command proposals, not evidence.
`herd init` and `herd reopen` refuse missing strict requirements. If refused, tell the
human what is missing and where the host environment needs to be fixed; do not weaken the
contract. An undeclared environment is not a refusal. Read the repo's own development instructions
and use the real project checks.
