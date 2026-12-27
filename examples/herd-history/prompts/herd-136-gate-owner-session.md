Stop gate: block only the session that owns the task, not a parent that spawned it

Part of #135

Part of #135 (field use on another project, Herd 0.14.2; still present on main at 0.14.7, `gate()` in plugin/scripts/herd.py never reads which session is stopping).

## Goal
The Stop gate blocks only the session that owns the task (the one that ran `herd init`), so a parent session that spawned a headless Herd session into the same worktree can end its turn.

## Field evidence
- A parent agent session started `claude -p "/herd:run ..."` in the worktree it was working in. Herd's Stop hook then also ran in the parent and blocked its turn end 3 times with "evidence is stale ... run herd verify", while the child was running `herd verify` itself. Running verify from the parent would race the child in the same worktree.
- Each parent block also counts against the task's `gate_blocks`, so the owner's own stop budget is used up by another session.

## Reproduction (synthetic)
`herd preinit` with a hook JSON whose `transcript_path` is owner.jsonl records the owner; `herd init t g --quick false`; then `herd gate` with `transcript_path` parent.jsonl prints a block ("Herd task `t` is not done (2/3 ...)"), the same as for the owner.

## Success criteria
- A Stop from a session that is not the task's recorded owner is allowed and does not count a block. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && touch owner.jsonl parent.jsonl && printf '{"tool_name":"Bash","tool_input":{"command":"python3 %s/plugin/scripts/herd.py init t g --quick false"},"cwd":"%s","transcript_path":"%s/owner.jsonl"}' "$R" "$d" "$d" | python3 "$R/plugin/scripts/herd.py" preinit && python3 "$R/plugin/scripts/herd.py" init t g --quick false >/dev/null && out=$(printf '{"transcript_path":"%s/parent.jsonl","cwd":"%s"}' "$d" "$d" | python3 "$R/plugin/scripts/herd.py" gate) && test -z "$out" && test ! -f .herd/tasks/t/gate_blocks
- The owner session is still blocked while the task is not done. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && touch owner.jsonl && printf '{"tool_name":"Bash","tool_input":{"command":"python3 %s/plugin/scripts/herd.py init t g --quick false"},"cwd":"%s","transcript_path":"%s/owner.jsonl"}' "$R" "$d" "$d" | python3 "$R/plugin/scripts/herd.py" preinit && python3 "$R/plugin/scripts/herd.py" init t g --quick false >/dev/null && printf '{"transcript_path":"%s/owner.jsonl","cwd":"%s"}' "$d" "$d" | python3 "$R/plugin/scripts/herd.py" gate | grep -q '"decision": "block"'

## When done
`herd gate` compares the hook's `transcript_path` with the `session` that `start.json` recorded at `herd init` (paths compared after resolving symlinks). A different session stops freely and leaves `gate_blocks` untouched. A task with no recorded session (Herd could not see it), or a hook without `transcript_path`, keeps today's behaviour: the gate blocks. A resumed owner session whose log path changed is the known limit to decide and document (CHANGELOG Known limits), not a reason to block every session.

## Behaviour the hidden tests check (added for the eval)

- Owners of the task: the session recorded in `start.json` at `herd init`, plus the latest session that the pre-init
  hook saw run a herd command (`python3 .../herd.py ...`) in this checkout. Only the latest such session is added; a
  non-herd command adds nothing. Paths are compared after resolving symlinks; the same file name in another folder
  is another session.
- A Stop from any other session is allowed and writes nothing: no `gate_blocks`, no `done_blocks`, no `stopped.json`,
  also when the task's evidence passes. The owner keeps its whole budget of `MAX_BLOCKS` (3) blocks.
- A session record that cannot be read (not JSON, not an object, a `log` that is not a string or holds a NUL,
  undecodable bytes) adds no session: only the `start.json` owner counts.
- Hook input of the wrong shape (a list, a number, a string, `{}`, a non-string `cwd`) keeps today's behaviour: a
  block. Input that is not JSON exits non-zero. Never a traceback.
- A `transcript_path` that is null, empty, not a string, or holds a NUL or a lone surrogate blocks. A `start.json` that cannot be read, or whose `session` is missing, empty, not a string or holds a NUL, counts as no recorded session: the gate blocks.
