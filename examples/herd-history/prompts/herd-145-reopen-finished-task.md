Stop gate blocks a new /herd:run session that continues a finished task

## Summary
In Herd 0.14.11, a new `/herd:run` session that continues a task finished in an earlier session (for example, to merge the base branch or fix review comments on the same PR) is blocked at Stop 3 times with "no Herd task was started". The task exists and its folder is in the checkout. There is no command to reopen a finished task in a new session, so the gate cannot be satisfied without starting a second task.

## Version
herd 0.14.11 (tag `v0.14.11`, commit 00211fa), Claude Code, headless sessions (`claude -p`).

## Steps to reproduce
1. Session A: `/herd:run <goal>` with `herd init my-task`, build, `herd done` passes, open a PR from `herd/my-task`.
2. The base branch moves and the PR has conflicts.
3. Session B (a new session in the same worktree): `/herd:run Continue the existing Herd task my-task: merge the base branch and resolve the conflicts.` The session merges, edits files, reruns the checks and tries to stop. It does not run `herd init`, because the task already exists.

## Expected
Session B can continue `my-task` (or reopen it), and the Stop gate accepts that the session works on an existing task.

## Actual
The Stop gate blocks the stop 3 times (`MAX_BLOCKS`) with:

    This session was started with /herd:run and edited files, but no Herd task was started (1/3 stop attempts blocked). ...

and then releases it. The session spends 3 extra turns, and an agent following the message may start a needless new task.

## Cause
In `plugin/scripts/herd.py`:
- After `herd done`, no task is active, so `gate` falls through to `_gate_no_task`.
- `_skipped_init` returns False only when a `.herd/tasks/*/start.json` names this session's log, or when this session or its subagents ran `herd.py init`.
- `my-task/start.json` names session A's log, not session B's. Session B ran no `init`, has a `/herd:run` request and edited files, so `_skipped_init` returns True and the gate blocks.

Seen in 2 of 2 follow-up sessions of this kind.

## Possible fixes
- Add `herd reopen <slug>`, which makes a finished task active again and records the new session (for example, a `sessions` list in `start.json`). The gate then treats the session as the task's owner, and `herd done` must pass again.
- Or: in `_skipped_init`, also accept a session whose `/herd:run` request names an existing task folder in this checkout.

The first option keeps the evidence honest, because the reopened task must pass `herd done` again after the new edits.

## Behaviour the hidden tests check (added for the eval)

- Build the first option: `herd reopen <slug>` (CLI) and `reopen_task(root, slug)` in `herd.py`.
- On success it prints `reopened <slug>`, writes the slug to `.herd/active`, and adds the session that ran it to a
  `sessions` list in the task's `start.json` (the original `session` stays; a session is listed once however often
  it reopens). The pre-init hook (`herd preinit`) records the session when it sees a Bash call running
  `herd.py reopen`, as it does for `herd.py init`.
- The Stop gate then treats that session as the task's owner: an edit after the reopen makes the evidence stale (the
  block reason says `evidence is stale`), `herd done` fails until `herd verify` passes again, and after `herd done`
  the session stops with no "no Herd task was started" block and no `.git/<NOINIT_FILE>` record.
- Refused, exit 1, message on stderr, nothing changed: a cancelled task (`was cancelled`), a slug with no task folder
  (`no task <slug>`, also for a path such as `../x`), and no slug at all. `reopen_task` raises `ValueError` with
  `<other> is still active` while another task is active.
