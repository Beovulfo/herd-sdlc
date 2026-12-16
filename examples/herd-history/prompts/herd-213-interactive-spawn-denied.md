Interactive terminal: Herd's guard denies every designer and builder spawn (launch blocker)

## Goal
In an interactive Claude Code terminal, `/herd:run` can start Herd's designer and builder subagents, so a new user's first run works.

## Found
PR #212 (demo re-recording, 2026-11-29): Herd 0.16.1 in an interactive terminal (Claude Code 2.1.332) cannot spawn `herd-builder`. That session's Agent tool does not offer `run_in_background`, so every call omits it, and the guard (`plugin/scripts/herd.py`, `guard()`, the `tool == "Agent"` branch) denies any Herd subagent call that is not `run_in_background: false`. The demo had to set `CLAUDE_CODE_FORK_SUBAGENT=0` to record. Headless `claude -p` (the benchmark) offers the parameter, which is why the benchmark did not catch it.

## Success criteria
- A spike states, with evidence from a real interactive session (hook input logged), what the Agent tool's `tool_input` holds for a Herd subagent spawn with and without `CLAUDE_CODE_FORK_SUBAGENT`, and whether that spawn runs in the foreground. check: the spike note in `docs/spikes/` quotes the logged hook inputs
- The guard allows a Herd subagent spawn whose `tool_input` has no `run_in_background` when the spike shows it runs in the foreground, and still denies `run_in_background: true`. check: `python3 -m unittest tests.test_herd_guard tests.test_guard_subagent tests.test_guard_mutants`
- A real interactive `/herd:run` on a small repo, without `CLAUDE_CODE_FORK_SUBAGENT=0`, starts the designer and the builder with no guard denial. check: the PR quotes the session's guard notes (none) and the `.herd/tasks/<slug>/` evidence

## When done
`/herd:run` works in an interactive terminal with Claude Code's default settings; `assets/demo/start.sh` no longer needs `CLAUDE_CODE_FORK_SUBAGENT=0`. Plugin version 0.16.2 with a CHANGELOG entry. Launch blocker for the HN post.
