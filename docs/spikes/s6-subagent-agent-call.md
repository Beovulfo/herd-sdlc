# Spike S6: the PreToolUse input of an Agent call made from a subagent

Goal: issue #181. A Collie subagent that ran `/herd:run` (task `guard-178`, Herd 0.14.9) reported that the guard denied its `herd:herd-designer` call as "cannot run in background" though it passed `run_in_background: false`. Find what the guard receives from a subagent. Run on 2026-11-29 with Claude Code 2.1.332.

## Method
1. A temporary `PreToolUse` hook (matcher `Agent`) in the project's `.claude/settings.local.json` appended its stdin to a file in a `mktemp -d` folder outside the repository.
2. The main session spawned a `general-purpose` subagent in the foreground (`run_in_background: false`). The subagent made one Agent call: `subagent_type` `herd:herd-designer`, `model` `sonnet`, `run_in_background` `false`.
3. The hook file held two inputs: the main session's call and the subagent's call. Shown below, with the session paths shortened and the main session's `prompt` replaced by the harness's placeholder.

## Recorded input (the subagent's Agent call)
```json
{
  "session_id": "f8ce4925-8c19-45cc-8273-f7912b3e2918",
  "transcript_path": "~/.claude/projects/<project>/f8ce4925-8c19-45cc-8273-f7912b3e2918.jsonl",
  "cwd": "<project>",
  "prompt_id": "b109cfb3-2d48-4b6a-9322-971e690dd176",
  "permission_mode": "dontAsk",
  "agent_id": "aba126c6881a57b94",
  "agent_type": "general-purpose",
  "effort": {"level": "medium"},
  "hook_event_name": "PreToolUse",
  "tool_name": "Agent",
  "tool_input": {
    "description": "spike",
    "prompt": "Just reply ok, do nothing else.",
    "subagent_type": "herd:herd-designer",
    "model": "sonnet",
    "run_in_background": false
  },
  "tool_use_id": "toolu_017ySVZ4mNngeQSoSNbtrQsa"
}
```

## Findings
- From a subagent, the hook input carries `tool_input.run_in_background: false` exactly as the main session's does. The only difference is two extra fields, `agent_id` and `agent_type`, which name the calling subagent.
- Herd's guard (`herd.guard`, `Agent` branch) reads `tool_input.run_in_background is False`, so it allows this input. The call ran and returned "ok".
- The #178 denial was not reproduced. Its wording, "cannot run in background", is not the guard's ("cannot run in the background"), so the report may be a paraphrase. The input that session sent is in the issue: it also had `run_in_background: false`.
- Not tried: a task active in the project while the subagent spawns the designer, and whether `herd done` then sees the designer's `SubagentStop`. The guard's `Agent` branch runs before any task check, so an active task does not change its decision.

## Decision
No change to the guard's decision. Its denial now names the value it received, so a future denial shows the real input. The run skill and `docs/how-it-works.md` name the route proven to work: a headless `claude -p "/herd:run ..."` session in the project.
