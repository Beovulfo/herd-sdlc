herd init after herd cancel records the cancelled task's branch as the PR base

## Goal
After `herd cancel`, a new `herd init` records the real PR base (for example `main`), not the cancelled task's branch, so `herd pr` opens the PR against the right branch.

## Evidence
On 2026-11-28, task `guard-subshell` was cancelled, and `herd init guard-178 ...` ran in the same worktree. `.herd/tasks/guard-178/base` contained `herd/guard-subshell`, the cancelled task's branch, which was never pushed. `herd pr` then failed in `gh pr create` with "Base ref must be a branch", and the PR (#179) had to be opened by hand with `--base main`.

Cause, on main at 0.14.14:
- `herd cancel` (`cancel_task`, `plugin/scripts/herd.py` around line 591) leaves the session on the branch `herd/<cancelled slug>`.
- `task_branch` (around line 699) cuts `herd/<new slug>` from the current branch and writes `_pr_base(root, current branch)` to `base`.
- `_pr_base` (around line 640) returns the branch itself when it has no upstream. So the base becomes `herd/guard-subshell`.

## Success criteria
- `herd init a ...`, `herd cancel a`, then `herd init b ...` on a repo whose start branch is `main` records `main` in `.herd/tasks/b/base`. check: a unit test in `tests/`
- The same when task `a` was started from a branch that tracks `origin/main` without being on the remote (the #148 case): the base is `main`. check: same test module
- A new task started on purpose from a pushed feature branch still records that branch. check: same test module
- Each test runs in under 3 s. check: `tests/check_test_seconds.py` in CI

## How to verify
Run the new tests, then revert the fix and confirm the first test fails with the base `herd/a`.

## When done
Plugin change: add a bullet to the `## 0.14.14` CHANGELOG section (unreleased). Build with `/herd:run` in a main session (see #181).

## Behaviour the hidden tests check (added for the eval)

- The cancelled task's branch is skipped only when it is not on the remote. If `herd/a` was pushed (`git push -u origin herd/a`) before `herd cancel a`, a following `herd init b` in the same checkout records `herd/a` in `.herd/tasks/b/base`.
