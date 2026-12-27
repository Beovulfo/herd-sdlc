herd pr targets an unpushed start branch as the PR base

## Problem
An orchestrator gives each task its own worktree with `git worktree add -b work <path> origin/main` and runs a plain `herd init <slug>` there. Herd cuts `herd/<slug>` from `work` and records `work` in `.herd/tasks/<slug>/base`. `work` was never pushed, so `herd pr` runs `gh pr create --base work` and GitHub refuses it: the base branch does not exist on the remote. The guard also blocks a plain push in the task, so the agent cannot work around it and ends with a committed but unpublished branch.

## Repro
1. `git worktree add -b work ../wt origin/main && cd ../wt`
2. `herd init t1 "goal"`
3. `cat .herd/tasks/t1/base` prints `work`; `herd pr t1` fails on the base.

## Expected
The base is the branch the start branch tracks on its remote (`main` here) when the start branch itself is not on the remote. A pushed start branch stays the base, as today.

## Behaviour the hidden tests check (added for the eval)
- `herd init` records the base in `.herd/tasks/<slug>/base`: for an unpushed start branch made from `origin/trunk`, that
  file holds `trunk`. Resolving the base only when `herd pr` runs is not enough.
