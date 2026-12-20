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

## Behaviour the hidden tests check (added for the eval)

- Checks come from one call, `gh pr checks BRANCH --json name,state,bucket`; only `bucket` decides, the exit code is
  not read. A `--draft` request makes no checks call.
- Decision: any `fail` or `cancel` bucket: red. Else any `pending`: waiting. Else all `pass` or `skipping`: green. No
  checks at all (or gh prints nothing, whatever its exit code): waiting when the repository has `.github/workflows`,
  green when it has none.
- Red: the PR ends as draft, `herd pr` exits non-zero and names every failed or cancelled check on stderr (each name
  once per failed entry; two checks with the same name, one passing and one failing, are red in either order).
  Waiting: the PR ends as draft, exit 0, and the output contains `gh pr ready BRANCH`. Green: a new PR is created
  ready, an open PR is left as it is.
- A new PR that is not green is created with `--draft` (or created and then turned back); an open ready PR is turned
  back with `gh pr ready BRANCH --undo`.
- Output that cannot be read (not JSON, not a list, an entry that is not an object, a `name` that is not a string, a
  missing or unknown `bucket`) leaves the PR draft, exits 1 with a message on stderr, and no traceback, even when the
  other entries are green.
- `open_pr(root, slug, yes=True)` runs the same gate: on red it records the PR URL in `.herd/tasks/<slug>/pr` and
  then raises `ValueError` naming the failed checks; on green it returns the URL.
