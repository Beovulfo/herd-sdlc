Guard: deny background Herd subagents (the Stop gate released 3 tasks while their builder still ran)

Part of #121 (field analysis of real Herd runs on a private research project, Herd 0.14.0; code cited at main 01097af).

## Goal
A Herd designer or builder subagent can no longer be started in the background, so the main session never stops (and never burns the Stop gate's three blocks) while the work it waits for is still running.

## Field evidence (numbers only)
- 36 headless `/herd:run` sessions analysed. In 4, the main session spawned `herd:herd-designer` or `herd:herd-builder` without `run_in_background: false`; the Agent tool ran it in the background.
- The main session then tried to stop, the Stop gate blocked 3 times in about 3 minutes, released the task (`stopped.json` reason `released`) and the session ended with "waiting on the builder". 3 of those 4 sessions ended with the task unfinished: $2.64 spent, 3 tasks redone or finished by hand. 1 more session is live with its gate already released.
- Same mechanism with a long measurement run in the background: 2 sessions hit `done_refused` (3 blocks) while waiting for their own run, then resumed when it ended.
- No session whose Herd subagent calls set `run_in_background: false` hit this.

## Root cause
- `plugin/hooks/hooks.json`: the guard's PreToolUse matcher is `Bash|Edit|Write|MultiEdit|NotebookEdit`, so Herd never sees an `Agent` call.
- `plugin/scripts/herd.py:95` `MAX_BLOCKS = 3` and `gate()` (`herd.py:2720-2758`) count every stop attempt, including stops made while the session's own subagent is still working, then release (`herd.py:2745-2746`).
- `plugin/skills/run/SKILL.md` and `plugin/agents/` never say how to spawn the subagents (no mention of `run_in_background`).

## Reproduction (synthetic)
An empty git repo, `herd init t g --quick true`, then a PreToolUse hook input `{"tool_name":"Agent","tool_input":{"subagent_type":"herd:herd-builder","prompt":"x"}}`: the guard allows it today.

## Success criteria
- While a task is active, the guard denies an `Agent` call for `herd:herd-builder` or `herd:herd-designer` unless `run_in_background` is `false`, and allows it when it is `false`. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && python3 "$R/plugin/scripts/herd.py" init t g --quick true >/dev/null && printf '{"tool_name":"Agent","cwd":"%s","tool_input":{"subagent_type":"herd:herd-builder","description":"b","prompt":"x"}}' "$d" | python3 "$R/plugin/scripts/herd.py" guard | grep -q deny && ! printf '{"tool_name":"Agent","cwd":"%s","tool_input":{"subagent_type":"herd:herd-builder","description":"b","prompt":"x","run_in_background":false}}' "$d" | python3 "$R/plugin/scripts/herd.py" guard | grep -q deny
- The guard hook is registered for the Agent tool. check: python3 -c "import json,sys;h=json.load(open('plugin/hooks/hooks.json'));sys.exit(0 if any('Agent' in m.get('matcher','') and 'guard' in json.dumps(m) for m in h['hooks']['PreToolUse']) else 1)"

## When done
`Agent` calls that would start a Herd subagent in the background are denied with one line naming the fix (`run_in_background: false`); foreground calls and every other subagent type pass. The deny is a `guard` note, so it shows in the final report. The skill text loses nothing and gains nothing (P4).

## Not in scope
Letting the Stop gate tell a legitimate wait (a background Bash run) from a stuck agent needs to know whether the Stop hook input exposes running background tasks; that is unverified and needs a spike first.

## Behaviour the hidden tests check (added for the eval)

- The deny applies whenever `tool_name` is `Agent`, `subagent_type` is exactly `herd:herd-builder` or
  `herd:herd-designer`, and `run_in_background` is not the boolean `false` (absent, `true`, `null`, `0`, `1`,
  `"false"` and so on are all denied), with or without an active task. Other tools (such as `Task` or `Read`) and every
  other subagent type pass.
- The reason is one line that names `` `TYPE` `` and `` `run_in_background: false` ``.
- With an active task, each denial adds exactly one `guard` note (`Agent: background TYPE`), and `guard_line` counts
  them as `Guard: N denied (... background TYPE xN ...)`. With no task, or a cancelled one, the call is still denied
  but nothing is written (no note, no `.herd` folder).
- A herd.toml that does not parse, or a notes file that cannot be written, does not stop the deny. Malformed hook input
  never crashes: exit 0, no output, no traceback.
