herd pr refuses ready for review while CI is red

Evidence (review, 2026-12-04): a private research project PR #97 was marked ready for review while its CI was red, and sat 8 days with nothing watching it. The maintainer's rule is ready only on green.

## Goal
`herd pr` never marks a PR ready for review while its CI is red or still running, and says what blocks it.

## Success criteria
- `herd pr` with a ready request leaves the PR as draft and exits non-zero when any check on the head commit has failed, naming the failed check. check: `python3 -m unittest tests.test_pr_ready_gate`
- When checks are still running, `herd pr` leaves the PR as draft and prints the command that marks it ready once green. check: `python3 -m unittest tests.test_pr_ready_gate`
- With all checks green (or a repo without CI), the PR is marked ready as today. check: `python3 -m unittest tests.test_pr_ready_gate`

## When done
No Herd PR can show ready for review with red CI; check state comes from `gh pr checks` (structure only), with gh faked in tests.

## Exact output (added for the eval: the hidden tests check this wording)
- While checks are still running, the printed command is `gh pr ready BRANCH` (the PR head branch, such as `herd/t`).
