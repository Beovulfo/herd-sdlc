/herd:run inside a subagent cannot spawn the Herd designer, so herd done refuses at the end

## Goal
A `/herd:run` started inside a subagent can either spawn the `herd:herd-designer` and `herd:herd-builder` subagents in the foreground, or Herd tells it at `herd init` which route works, instead of failing at `herd done`.

## Evidence
On 2026-11-28 a Collie subagent ran `/herd:run` for #178 (task `guard-178`, PR #179):
- Its Agent call for `herd:herd-designer` was denied by the guard: "`herd:herd-designer` cannot run in the background". The agent reports that it passed `run_in_background: false`. Not yet confirmed from the hook input.
- The guard (`plugin/scripts/herd.py` around line 2834) allows the call only when `tool_input.run_in_background is False`. That is correct for a main session (#122). A subagent's Agent call may arrive without the field, or may always run in the background.
- The agent then designed and built in its own Opus session and logged `decision` notes. `herd done` refused: `not done: no design on sonnet: no design.json from herd-designer, this session not seen on sonnet`.

So Herd cannot be dogfooded from an orchestrating subagent. Herd's standard route fails at the last step, after all the work is done.

## Success criteria
- A spike records the real PreToolUse hook input of an Agent call made from inside a subagent, with and without `run_in_background: false`. check: the input JSON saved in `docs/spikes/`, with the Claude Code version
- Depending on the spike: either the guard allows a foreground Herd subagent from a subagent, or `herd init`/`herd status` warns at the start when the session cannot spawn Herd subagents and names the route that works (a headless `claude -p "/herd:run ..."` session in the project). check: a unit test on the guard or status output for the recorded input
- The run skill and `docs/how-it-works.md` say how to run Herd from an orchestrating agent. check: `tests/test_docs_sync.py` or a grep in a test

## When done
Plugin change: bump the version and add a CHANGELOG entry. Build with a headless `/herd:run`.

## Exact output (added for the eval: the hidden tests check this wording)
- A guard denial of a Herd subagent names what it received: `` received `run_in_background: true` `` or `` received no `run_in_background` ``, and says to pass `run_in_background: false`.
