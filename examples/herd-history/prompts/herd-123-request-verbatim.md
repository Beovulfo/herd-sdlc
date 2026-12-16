herd init: take the request verbatim from the session's /herd:run message, not from --request

Part of #121 (field analysis of real Herd runs on a private research project, Herd 0.14.0; code cited at main 01097af).

## Goal
`herd init` records the human's message verbatim from the session log, so a builder can no longer store a summary as the request and redo the task.

## Field evidence (numbers only)
- 11 of 36 sessions had a lossy or missing request.
- 6 sessions noticed after `herd init` that `request.md` held their own summary (usually when `herd check` refused `inputs readings[0]` as "not a verbatim quote"), cancelled and re-initialised under a new slug (`-2`, `-v2`, `-cancelled1`, an issue number). One session did it twice. Time to the cancel: 59 s to 3.2 min each.
- 1 session found the paraphrase at 6 min and fixed it at 14 min: the guard (correctly) denied editing `request.md`, so it had to re-run init.
- 2 sessions kept a condensed request and flagged human criteria as `human-change` for the human to confirm; 2 sessions passed no `--request` at all, so the verbatim check was skipped (warning only).
- Estimated loss, prorated by wall time: about $0.88 and 19 minutes.

## Root cause
- `plugin/scripts/herd.py:2866` takes `--request` from the agent, and `init_task` writes it as is (`herd.py:531-532`). Herd never reads the human's words itself, though it already records the session log at init (`start.json` `session`, from `_seen_session`, `herd.py:359`).
- In the session log the human's message is structural: `<command-name>/herd:run</command-name>` followed by `<command-args>...</command-args>`. No word matching is needed (P5).

## Reproduction (synthetic)
A session log whose first user message is `/herd:run` with args `Add hello.sh that prints hi`; the pre-init hook sees `herd status`; then `herd init t g --request summary`: `request.md` says `summary`.

## Success criteria
- When the recorded session log has a `/herd:run` message, `request.md` holds its `<command-args>` text verbatim, whatever `--request` says. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && printf '%s\n' '{"type":"user","message":{"role":"user","content":"<command-message>herd:run</command-message>\n<command-name>/herd:run</command-name>\n<command-args>Add hello.sh that prints hi</command-args>"}}' > "$d/s.jsonl" && printf '{"tool_name":"Bash","cwd":"%s","transcript_path":"%s/s.jsonl","tool_input":{"command":"python3 herd.py status"}}' "$d" "$d" | python3 "$R/plugin/scripts/herd.py" preinit && python3 "$R/plugin/scripts/herd.py" init t g --request summary >/dev/null && grep -qx "Add hello.sh that prints hi" .herd/tasks/t/request.md
- With no `/herd:run` message in the log, `--request` is still recorded as given. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && python3 "$R/plugin/scripts/herd.py" init t g --request "plain words" >/dev/null && grep -qx "plain words" .herd/tasks/t/request.md && cd "$R" && python3 -m unittest tests.test_request_from_log

## When done
`herd init` prints which source it used ("request: from the session log" or "request: from --request"). A `--request` that differs from the log is kept as a `decision` note, not as the request. The run skill's instruction to pass the verbatim message shrinks to one line.

## Exact output (added for the eval: the hidden tests check this wording)
- The decision note quotes the `--request` text on one line (line breaks become spaces).
