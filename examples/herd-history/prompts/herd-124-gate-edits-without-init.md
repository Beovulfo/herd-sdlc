Stop gate: block a /herd:run session that edits files but never runs herd init

Part of #121 (field analysis of real Herd runs on a private research project, Herd 0.14.0; code cited at main 01097af).

## Goal
A session started with `/herd:run` cannot stop after editing files without ever running `herd init`, so a model that skips Herd is sent back to it.

## Field evidence (numbers only)
- 1 of 36 sessions (Haiku, docs-only request) ran `herd status` (which printed "no active task: run `herd init`"), then edited 3 files, committed, pushed and opened a PR with no `.herd/tasks` folder. 0.5 min, $0.01.
- The operator rejected it and reran the same request on Sonnet: 3.4 min, $0.43.
- The Haiku session's own final report said "I did not run the herd init / criteria / attack workflow ... docs-only".

## Root cause
- `plugin/scripts/herd.py:2723` `gate()` returns None (allow) whenever no task is active. Herd does not look at whether this session was started with `/herd:run`, though the Stop hook input has `transcript_path` and the log marks the command structurally (`<command-name>/herd:run</command-name>`).
- The guard is off with no active task (`herd.py:2549`), so nothing else notices either.

## Reproduction (synthetic)
A session log with a `/herd:run` user message and one `Edit` tool call, no `.herd/`; feed the Stop hook input to `herd gate`: it prints nothing (allows).

## Success criteria
- The Stop gate blocks a session whose log has a `/herd:run` message and an edit, when no task was started, and stays silent for a session without `/herd:run`. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && printf '%s\n' '{"type":"user","message":{"role":"user","content":"<command-message>herd:run</command-message>\n<command-name>/herd:run</command-name>\n<command-args>Fix the typo in README.md</command-args>"}}' '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"t1","name":"Edit","input":{"file_path":"README.md","old_string":"a","new_string":"b"}}]}}' > "$d/s.jsonl" && printf '{"hook_event_name":"Stop","cwd":"%s","transcript_path":"%s/s.jsonl"}' "$d" "$d" | python3 "$R/plugin/scripts/herd.py" gate | grep -q '"block"' && printf '%s\n' '{"type":"user","message":{"role":"user","content":"Fix the typo"}}' > "$d/p.jsonl" && ! printf '{"hook_event_name":"Stop","cwd":"%s","transcript_path":"%s/p.jsonl"}' "$d" "$d" | python3 "$R/plugin/scripts/herd.py" gate | grep -q '"block"'

## When done
The block reason says to run `herd init <slug> "<goal>"` (or `herd cancel` with a reason if the human dropped the task). It uses the same `MAX_BLOCKS` circuit breaker, so a session that truly cannot start a task still stops after 3 blocks, and the release is recorded. Sessions that never invoked `/herd:run` are untouched.
