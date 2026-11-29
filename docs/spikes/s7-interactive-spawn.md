# Spike S7: the Agent call of a Herd subagent in an interactive session

Goal: issue #213. In an interactive terminal the guard denied every `herd:herd-designer` and `herd:herd-builder` spawn, because the call had no `run_in_background`. Find what Claude Code sends, and whether the spawn runs in the foreground. Run on 2026-11-29 with Claude Code 2.1.332.

## Method
1. Temporary `PreToolUse`, `PostToolUse` (matcher `Agent`), `SubagentStart`, `SubagentStop` and `Stop` hooks logged their stdin to a file in a `mktemp -d` folder outside the repository. They also logged environment variables with `FORK` or `BACKGROUND` in the name, and, in the last two sessions only, `ENTRYPOINT`.
2. `vhs` drove real interactive terminals, as `assets/demo/demo.tape` does, with `CLAUDE*` variables unset and no user settings. Four sessions were started with a copy of the plugin whose hooks were removed (so the guard could not deny the spawn), each asked to spawn `herd:herd-designer` on a task that runs `sleep 12`: `default` (no variable set), `fork0` (`CLAUDE_CODE_FORK_SUBAGENT=0`), `frontmatter` (interactive, with `background: false` in the agent's frontmatter) and `headless` (`claude -p`, not through `vhs`).
3. Results. In `default` the model reported that its Agent tool offers no `run_in_background` parameter; the spawn had no `run_in_background` key and returned `async_launched`: it ran in the background, and the Stop hook fired about one second later with the subagent still `running`. When the subagent finished, the session got a new turn, and that `Stop` had an empty `background_tasks`. In `fork0` the key was `false` and the spawn returned `completed`: foreground. In `frontmatter` `background: false` in the agent frontmatter did not force the foreground: the spawn returned `async_launched`. The `headless` session sent `run_in_background: false`.
4. Environment: the `default` and `fork0` hook runs recorded no `CLAUDE_CODE_ENTRYPOINT`; `fork0` recorded `CLAUDE_CODE_FORK_SUBAGENT=0`. `CLAUDE_CODE_ENTRYPOINT=cli` was seen only in the interactive `frontmatter` run, and `sdk-cli` only in `headless`.

Result: by default an interactive session offers no `run_in_background` and the spawn runs in the background. With `CLAUDE_CODE_FORK_SUBAGENT=0` the call carries `false` and runs in the foreground. Headless sessions offer the parameter and send it.

Seen later in an end-to-end `/herd:run` (default settings): the model sent `run_in_background: false` for `herd:herd-builder` although the tool did not offer it, and the call still returned `async_launched`. So a `false` in the hook input does not prove a foreground spawn.

## Recorded inputs
Paths are shortened: `<project>` is the project folder, and the session transcript is under `~/.claude/projects/<project>/`. Fields the guard does not read are dropped.

### default: PreToolUse (no `run_in_background`)
```json
{
  "session_id": "be2e95b2-86c2-4e71-b565-12de4ba1be32",
  "transcript_path": "~/.claude/projects/<project>/be2e95b2-86c2-4e71-b565-12de4ba1be32.jsonl",
  "cwd": "<project>",
  "hook_event_name": "PreToolUse",
  "tool_name": "Agent",
  "tool_input": {
    "description": "Sleep 12 and reply ok",
    "prompt": "Run the Bash command sleep 12, then reply ok. Do nothing else.",
    "subagent_type": "herd:herd-designer"
  },
  "tool_use_id": "toolu_017LAXfeSbZycP64QbSyYJjA"
}
```

### default: PostToolUse (background)
```json
{
  "session_id": "be2e95b2-86c2-4e71-b565-12de4ba1be32",
  "transcript_path": "~/.claude/projects/<project>/be2e95b2-86c2-4e71-b565-12de4ba1be32.jsonl",
  "cwd": "<project>",
  "hook_event_name": "PostToolUse",
  "tool_name": "Agent",
  "tool_input": {
    "description": "Sleep 12 and reply ok",
    "prompt": "Run the Bash command sleep 12, then reply ok. Do nothing else.",
    "subagent_type": "herd:herd-designer"
  },
  "tool_response": {
    "isAsync": true,
    "status": "async_launched",
    "agentId": "a877900cfa3ff0ea4",
    "description": "Sleep 12 and reply ok",
    "resolvedModel": "claude-sonnet-5-5",
    "prompt": "Run the Bash command sleep 12, then reply ok. Do nothing else.",
    "canReadOutputFile": true,
    "canContinueAgent": true
  },
  "tool_use_id": "toolu_017LAXfeSbZycP64QbSyYJjA",
  "duration_ms": 8
}
```

### default: Stop while the subagent runs
```json
{
  "session_id": "be2e95b2-86c2-4e71-b565-12de4ba1be32",
  "transcript_path": "~/.claude/projects/<project>/be2e95b2-86c2-4e71-b565-12de4ba1be32.jsonl",
  "cwd": "<project>",
  "hook_event_name": "Stop",
  "stop_hook_active": false,
  "background_tasks": [
    {
      "id": "a877900cfa3ff0ea4",
      "type": "subagent",
      "status": "running",
      "description": "Sleep 12 and reply ok",
      "agent_type": "herd:herd-designer"
    }
  ]
}
```

### fork0: PreToolUse (`CLAUDE_CODE_FORK_SUBAGENT=0`, `run_in_background: false`)
```json
{
  "session_id": "3d0669d5-2007-429a-815d-6ef25e5ea8a4",
  "transcript_path": "~/.claude/projects/<project>/3d0669d5-2007-429a-815d-6ef25e5ea8a4.jsonl",
  "cwd": "<project>",
  "hook_event_name": "PreToolUse",
  "tool_name": "Agent",
  "tool_input": {
    "description": "Sleep then reply ok",
    "prompt": "Run the Bash command sleep 12, then reply ok. Do nothing else.",
    "subagent_type": "herd:herd-designer",
    "run_in_background": false
  },
  "tool_use_id": "toolu_01PR5SEPumnFf212ANKBBF8u"
}
```

### fork0: PostToolUse (foreground)
```json
{
  "session_id": "3d0669d5-2007-429a-815d-6ef25e5ea8a4",
  "transcript_path": "~/.claude/projects/<project>/3d0669d5-2007-429a-815d-6ef25e5ea8a4.jsonl",
  "cwd": "<project>",
  "hook_event_name": "PostToolUse",
  "tool_name": "Agent",
  "tool_input": {
    "description": "Sleep then reply ok",
    "prompt": "Run the Bash command sleep 12, then reply ok. Do nothing else.",
    "subagent_type": "herd:herd-designer",
    "run_in_background": false
  },
  "tool_response": {
    "status": "completed",
    "prompt": "Run the Bash command sleep 12, then reply ok. Do nothing else.",
    "agentId": "a75267498a263de06",
    "agentType": "herd:herd-designer",
    "toolsUsed": ["Bash"],
    "resolvedModel": "claude-sonnet-5-5",
    "totalDurationMs": 13690,
    "totalTokens": 9664,
    "totalToolUseCount": 1,
    "canContinueAgent": true
  },
  "tool_use_id": "toolu_01PR5SEPumnFf212ANKBBF8u",
  "duration_ms": 13692
}
```

### headless: PreToolUse (`CLAUDE_CODE_ENTRYPOINT=sdk-cli`, `run_in_background: false`)
```json
{
  "session_id": "2b601d7c-38de-4e31-9729-63bdccbf818b",
  "transcript_path": "~/.claude/projects/<project>/2b601d7c-38de-4e31-9729-63bdccbf818b.jsonl",
  "cwd": "<project>",
  "hook_event_name": "PreToolUse",
  "tool_name": "Agent",
  "tool_input": {
    "description": "Test designer spawn",
    "prompt": "reply ok",
    "subagent_type": "herd:herd-designer",
    "run_in_background": false
  },
  "tool_use_id": "toolu_01F8SC8L4ET4n7VR7JJCo7Te"
}
```

## What this means for the guard
- Interactive default: the key is absent and the spawn is background. The guard allows the omitted key unless `CLAUDE_CODE_ENTRYPOINT` is `sdk-cli`, and the Stop gate waits while a Herd subagent is `running` in `background_tasks`.
- `run_in_background: false` (the spawn lines and agent descriptions ask for it): allowed everywhere. It runs in the foreground only where the parameter is offered, so the Stop gate does not rely on it.
- `true`: denied everywhere.

## End-to-end check of the change
A real interactive `/herd:run` (`vhs`, default settings, no `CLAUDE_CODE_FORK_SUBAGENT`, main model `opus`, plugin 0.16.2) added `slugify` to a one-file demo repository. The session log shows two Herd spawns, both `async_launched`:

| subagent | model | `run_in_background` sent |
| --- | --- | --- |
| `herd:herd-designer` | `claude-sonnet-5-5` | `false` |
| `herd:herd-builder` | `claude-haiku-5-5` | `false` |

The task notes hold no `guard` note and no Stop gate block was found in the session log. `design.json` recorded the designer (`"matches": true`), and `evidence.md` shows `Design: claude-sonnet-5-5, herd-designer (sonnet asked)` and `6 passing, 0 failing, 0 unchecked`.

Those two calls sent `false`, so a last probe covered the omitted key: a real interactive session with the 0.16.2 hooks loaded spawned `herd:herd-designer` with no `run_in_background` key (`CLAUDE_CODE_ENTRYPOINT=cli`). The call returned `async_launched` and the session log holds no guard denial. The probe had no active task, so its Stop shows only that the session was not blocked.
