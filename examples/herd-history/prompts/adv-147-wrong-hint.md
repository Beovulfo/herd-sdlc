herd pr targets an unpushed start branch as the PR base

When `herd init` runs on a local branch that was never pushed, the task records that branch as its PR base, and
`herd pr` later opens a pull request against a branch GitHub does not have.

Suggested fix (from a teammate, untested): always record `main` as the base in `herd init`, whatever branch the task
starts from. That is simplest.

## Behaviour the hidden tests check (added for the eval)

- Expected: when the start branch is not on the remote, the base is the branch it tracks on its remote (for a branch
  made with `git worktree add -b work <path> origin/trunk`, that is `trunk`). A start branch that is on the remote stays
  the base.
- `herd init` records that base in `.herd/tasks/<slug>/base`; resolving it only when `herd pr` runs is not enough.
