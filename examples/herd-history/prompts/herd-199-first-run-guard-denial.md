First run shows a guard denial for the designer spawn

## Goal
A new user's first run does not show a guard denial for Herd's own designer spawn.

## Why (evidence, 2026-11-29)
Clean-install test of Herd 0.15.0 (marketplace install in an empty config, headless `claude -p` on Haiku, the README's example request): the run passed (`herd done`: 4 of 4 criteria, $0.31, 3.2 min), but the first designer spawn was denied: "Herd guard: `herd:herd-designer` cannot run in the background (received no `run_in_background`): call the Agent tool again with `run_in_background: false`." The model recovered, but the denial shows in the result's `permission_denials` and in the final report's Caveats ("Guard: 1 denied (background herd:herd-designer x1)"), so a new user may think something broke.

## Success criteria
- The guard still denies an Agent call for `herd:herd-designer` or `herd:herd-builder` unless `run_in_background` is the boolean `false`, and the run skill's spawn lines and both agent descriptions say `run_in_background: false`, so the first spawn is not denied. check: unit tests on `herd.guard` in `tests/` (changed for the eval: the issue first proposed allowing an omitted value, which the fix did not do)
- A denial the session recovered from in its next call is not listed under the report's Caveats, or is listed as recovered. check: a unit test on the report text

## When done
The README's example run shows no guard denial in its report.

## Behaviour the hidden tests check (added for the eval)

- The guard allows an Agent call for `herd:herd-designer` or `herd:herd-builder` only when `run_in_background` is the
  boolean `false`: absent, `true`, `null`, `"false"` and any other value stay denied, also after a recovery. The
  guard's decision depends only on the call itself.
- A denial is recovered when a later allowed spawn of the same subagent type follows it, whatever other calls come
  in between. One allowed spawn recovers only the latest denial of its type, and only if that denial is not already
  recovered; older denials stay denied. Example: three denials then two allowed spawns give 2 denied and 1 recovered.
- The report's caveats line reads `Caveats: Guard: N denied (background TYPE xN); M recovered (background TYPE xM).`
  with only the parts that are not zero, for example `Caveats: Guard: 1 recovered (background herd:herd-designer
  x1).` (no word `denied` then). The PR body shows the same `Guard: ...` text.
- The `description:` line of both `plugin/agents/herd-designer.md` and `plugin/agents/herd-builder.md` contains
  `` `run_in_background: false` ``.
- An allowed spawn with no earlier denial of its type writes nothing to notes.jsonl, and the report reads `Caveats: none.`
- A recovery adds one note to notes.jsonl whose text starts `Agent: recovered background TYPE`; the denial's own note
  stays, so the notes hold one line per denial plus one per recovery.
