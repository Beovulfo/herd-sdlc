Guard lets an edit through when the path goes through a symlink

## What happened
On a machine where the project folder is reached through a symlink (`~/work` points at `/data/work`), an agent wrote
a new `.env` with a real token, and another rewrote `.herd/tasks/<slug>/evidence.json` by hand. Both edits used the
symlinked path, and the guard allowed them. The same edits through the real path are denied.

## Repro
With an active task in `/data/work` and a symlink `/tmp/link` pointing at it, a PreToolUse hook input for `Write`
with `file_path` `/tmp/link/.env` (or `/tmp/link/.herd/tasks/t1/evidence.json`), or a Bash call
`echo x > /tmp/link/.env`, is allowed by `herd guard`.

## Expected
- The guard decides on the real path: it follows symlinks in the path (the file's own folder chain and the file)
  before it checks Herd's state files and the protected paths, so an edit through a symlink is denied exactly like the
  same edit through the real path, for the edit tools and for Bash writes.
- Matching stays case-insensitive as today: `.ENV`, `x.PEM` and `.herd/tasks/t1/Evidence.json` are denied too.
- Paths outside the project are still not judged by the protected-path rules.
