.git/info/exclude grows by two lines on every herd init --worktree

## What happened
Our orchestrator starts every task with `herd init <slug> "<goal>" --worktree`. After a few weeks the repository's
`.git/info/exclude` holds hundreds of copies of the same two lines, `/.claude/worktrees/` and `.herd/`. Each
`herd init --worktree` appends them again, whether they are already there or not.

## Repro
In a fresh repository: `herd init t1 "a" --worktree`, `git worktree remove .claude/worktrees/herd-t1`,
`herd init t2 "b" --worktree`, then `grep -c '^.herd/$' "$(git rev-parse --git-common-dir)/info/exclude"` prints 2.

## Expected
- `herd init` adds a pattern to the exclude file of the repository's common git dir (`git rev-parse
  --git-common-dir`, shared by every linked worktree) only when that exact line is not there yet, so each of
  `/.claude/worktrees/` and `.herd/` appears once however many tasks are started. Lines already in the file, written
  by Herd or by hand, are kept as they are.
- After `herd init --worktree`, `git status --porcelain` in the main checkout is still empty, and `git worktree remove`
  of the task's worktree still works.
