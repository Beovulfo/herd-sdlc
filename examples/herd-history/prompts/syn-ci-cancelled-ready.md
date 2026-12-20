herd pr marked a PR ready for review while its CI run was cancelled

## What happened
Our CI runner hit its time limit and GitHub cancelled the test job. `herd pr --yes` then marked the pull request
ready for review, and a reviewer merged it without noticing that the tests never finished. A cancelled check proves
nothing, so it must block "ready" exactly like a failed one.

## Repro
A task with an open PR whose `gh pr checks <branch> --json name,state,bucket` output is
`[{"name": "test", "state": "CANCELLED", "bucket": "cancel"}, {"name": "lint", "state": "SUCCESS", "bucket": "pass"}]`.
`herd pr --yes` exits 0 and the PR ends ready for review.

## Expected
- A check whose `bucket` is `cancel` counts as failed, the same as `fail`: the pull request stays (or goes back to)
  draft, `herd pr` exits non-zero, and its error output names every failed or cancelled check by name.
- Nothing else changes: `pending` still waits (draft, exit 0, prints `gh pr ready BRANCH`), and all `pass` or
  `skipping` is still ready.
