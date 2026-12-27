# Herd Fix Route: a cheap Haiku-only path for bug fixes and refactors

* **Author:** Toni
* **Status:** Built on branch `herd/fix-route` (issue #288), not merged. Two decisions changed the draft: the diff limit is 5 code files and 150 added lines, and D1's rule 3 (every named file exists) is dropped (see Decided after checking the data, and ANSWERS.md).
* **Date:** 2026-12-02
* **Issue:** #288, milestone M6 Subtract: every rule earns its cost

--------------------------------------------------------------------------------

## Decided after checking the data

* The diff limit is `FIX_LIMIT = (5, 150)`: the recorded 0.18.1 herd runs (herd-bench m5) of the 11 small and 7 hard tasks have at most 4 code files (refactors) and at most 115 added lines. The draft's 3 was not measured.
* D1 has two rules, not three: a real record with no floor rule, and tracked code in the repository. Rule 3 is dropped (see D1).
* Issue #301: `herd init` takes the route by itself, from the same check as `herd triage`; `--standard` is the only override, and `herd reopen --standard` turns a fix that outgrows the limit into a standard task in place. This replaces the "agent chooses" decision and Open Question 2 below.
* `tests/test_fix_route.py` and `tests/routing_eval.json` are the tests; the 20 suite requests are routed by `herd triage` in `tests/test_routing_eval.py`.

## Overview

Herd gets a third route, `fix`, next to `quick` and `standard`. It is for a small change to code that already exists: a bug fix or a refactor. On the fix route every step runs on Haiku (no Sonnet call), and code keeps the route honest: `herd init --fix "<check>"` refuses a high risk floor, and `herd done` refuses when the diff grows past 3 code files or 150 added lines, or when the first verify had no failing check or no passing one. `herd triage` suggests the route from the repository's structure, never from the request's words. Version 1 keeps every standard design step, on Haiku: that is the configuration measured at 11 of 11. Which steps the route drops (the second look and the six attacks) is decided by one benchmark leg that switches those rule groups off with #241's benchmark switch, not by this design.

**Terms.**
* Route: the `route` key in `task.toml`, today `quick` or `standard`. It selects which rules `herd done` applies.
* Red run: the first `herd verify` that runs a check, stored in `red.json` with `failed` and `total`.
* Red first: today's rule that no code changed before the red run (`_early_code`, `herd done` "red first not proven").
* Second look: `herd design-brief` answered in `ANSWERS.md` before red (`design_problems`).
* The six attacks: the `tried` notes `attack_problems` requires on the standard route.
* Rule group: #241's named set of refusals, with a switch that turns one group off for benchmark runs only.
* Code file: a path `is_code()` accepts: not docs, config, tests, Herd state or build output.

## Problem

On small fixes Herd ties plain Haiku and costs far more. From `examples/SUITE.md` (Herd 0.18.1, Haiku builder):

| Leg | Passed | $ per task |
| --- | --- | --- |
| Herd, Sonnet design (default), 11 bug fixes and refactors | 9 of 11 | 0.24 |
| Herd, Haiku design (`[models] design = "haiku"`), same 11 | 11 of 11 | 0.06 |
| Plain Haiku, same tasks | ties Herd | 0.012 |
| Herd, Sonnet design, 7 harder SWE instances x 3 | 6.0 of 7 | 0.26 |
| Plain Haiku, same | 6.0 of 7 | 0.014 |

The Sonnet design call is the largest cost on these tasks, and on this data it buys nothing: the Haiku design passed 11 of 11 at a quarter of the cost (one run per task, no interval). On the two greenfield benchmarks the full route is what gives 48 of 48 in 20 of 20 runs, so the cheap path must not leak onto them.

Today a user who wants the cheap path must edit `herd.toml [models]` for the whole repository, and nothing stops a feature from taking it. The `quick` route is cheaper still, but it is for one file and one criterion, and it already refuses a high floor and nothing else.

## Goals

* G1 Route suggestion by structure: `herd triage "<text>"` prints a second line `route: fix (<why>)` or `route: standard (<why>)`. Test: `tests.test_fix_route.TriageRoute` (a repo with tracked code and a request naming an existing file gives `fix`; an empty repo, a named file that does not exist, a matched floor rule or a broken `herd.toml` gives `standard`).
* G2 Haiku for design and build: a task started with `herd init <slug> "<goal>" --fix "<check>"` stores `models = {design: haiku, build: haiku}` in `start.json`, and `herd status` prints `Models: design haiku, build haiku (fix route)`. A key set explicitly in `herd.toml [models]` wins. Test: `tests.test_fix_route.FixModels`.
* G3 Init: `herd init --fix "<check>"` writes a fix task with the check as C1, and refuses an empty check and a high floor read from the goal and the request. Test: `tests.test_fix_route.FixInit`.
* G4 Diff limit in code: `herd done` refuses a fix-route task with more than 5 changed code files or more than 150 added lines in code files since `herd init`, naming both numbers and the way out. `herd verify` prints the same line as a warning as soon as the limit is crossed (catch it early, P7). Test: `tests.test_fix_route.DiffLimit`.
* G5 Red first, stronger: on the fix route `herd done` refuses unless the red run had at least one failing check (the bug or the missing structure) and at least one passing check (the existing behaviour that must keep working). Both are exit codes already stored in `red.json`. The existing "red first not proven" rule still applies. Test: `tests.test_fix_route.FixRed`.
* G6 Standard and quick unchanged. Test: `python3 -m unittest tests.test_triage tests.test_herd` pass with no edit to their assertions.
* G7 Composes with #241: every standard-route rule group applies to `fix`, the new refusals (D3, D4) form one group `fix-route`, and leg B turns groups off with #241's switch, not a second mechanism. Test: `tests.test_rule_groups` (from #241) lists `fix-route`; `tests.test_fix_route.StandardGroupsApply` runs a fix task with no attack notes and no ANSWERS.md and sees the standard refusals.

## Non-Goals

* No Sonnet builder and no "use Sonnet" detection: #289 is parked (closed, not planned).
* No change to the `quick` route. Folding `quick` into `fix` is a follow-up only if the lean arm wins (Alternatives, C).
* No PR by default on any route (regression #202, #206).
* No input-form or narrowing refusals on the fix route, and no new word list (regressions #214, #216, #217, #218; P5).
* No second look on the designer's hand-solved case (regression #219, #220).
* No `herd split` or "part = N": parked.
* No `herd.toml` knob for the diff limit in this version: constants only, until a real repository needs another number.

## Open Questions

Each has the decision taken here; the gate can overturn it.

1. Which design steps does the fix route drop? Decision: ship the measured configuration first (Haiku on every step, second look and six attacks kept: the 11 of 11 at $0.06 row), and let the lean leg (Benchmark, leg B) show the data for dropping the second look and the attacks. Toni decides from the data (P16).
2. What happens when a fix outgrows the limit? Decision: `herd done` refuses and says `herd cancel <slug>`, then `herd init <slug>-std "<goal>"` on the standard route, with `herd note --late-red "<why>"` for the code already written. No route switch inside a task: switching from `fix` to `standard` after red would skip the standard design steps that come before red.
3. Should `herd init --fix` run the check and refuse one that passes? Decision: no. D4 refuses the same thing at `herd done` from `red.json`, which the first verify already writes; a run at init would add a side effect, a timeout path and a second copy of the rule.
5. Is the passing guard check (D4) an input-shape refusal like the closed #214 to #218? Decision: no. Those read the form of the request's inputs in `task.toml`; this reads two exit codes from the red run. Code cannot tell that the guard runs the tests of the changed module; the skill asks for that.
4. Does the limit count tests? Decision: no. `is_code()` already excludes tests, docs and config; a fix with a large new test is still a small fix.

## Critical User Journeys (CUJs)

### CUJ 1: A bug report in an existing repository
The request names `src/pkg/cache.py` and says a call raises. `herd triage` prints `risk: medium (default: no path rule matched)` and `route: fix (every named path exists; no floor rule matched)`. The agent runs `herd init cache-key "<goal>" --fix "python3 -m pytest tests/test_cache.py -k key"`: init writes a fix task with Haiku for design and build. Red run: C1 (the bug) fails, C2 (the existing tests of the module) passes. The fix touches one file, 12 lines. `herd done` passes.

### CUJ 2: A refactor
The request asks to move helpers from `debughelpers.py` to `helpers.py`. The red check is the structure check (`python3 -c "from pkg.helpers import X"`), which fails before the move; the guard check is the module's tests, which pass. Two code files change, 80 added lines: done.

### CUJ 3: A feature disguised as a fix
The agent picks `--fix` for a request that needs a new module. `herd verify` prints `fix route: 5 code files, 412 added lines (limit 5 and 150): finish on the standard route` after the first build verify. `herd done` refuses with the same numbers and the cancel and re-init commands.

### CUJ 4: A greenfield task (the benchmarks)
supermarket-route starts in a repository with no tracked code. `herd triage` prints `route: standard (no code in the repository to fix)`. If the agent picks `--fix` anyway, the solution's size crosses the diff limit and `herd done` refuses, so the run cannot finish on the cheap route.

### CUJ 5: A repository that pins its models
`herd.toml` has `[models] build = "sonnet"`. A fix task stores `design = haiku, build = sonnet`: the explicit key wins, the default does not.

## Design

### D1 Route choice by structure (`herd_triage.py` and the `triage` command in `herd.py`, about 20 lines)
`suggest_route(record, paths, tracked_code, tracked)` in `herd_triage.py` returns `("fix", why)` when all hold, else `("standard", why)`. The `triage` command in `herd.py` computes `tracked` (`git ls-files`) and `tracked_code` (that list filtered by `is_code`) and passes them in, since `herd_triage.py` cannot import `herd.py`.
1. the record is not a fallback and no floor rule matched (`status == "ok"`, `floor_rules` empty): a broken `herd.toml` or a sensitive path is never a cheap fix;
2. `tracked_code` is not empty: there is code to fix;
3. (dropped) every token `extract_paths` found that is a file exists in `tracked`. 5 of 18 fix requests name files that are not in the repository (repro scripts, a traceback path), so this rule would send them to standard.

Every input is a path, a glob result or a git listing. No word of the request is read as a signal (P5). `herd triage` prints it as a second line and adds `"route"` to `--json`. The route is a suggestion: the agent chooses at `herd init`, and code enforces the route chosen (D2 to D4). Known limit: a feature request that names no file in a repository with code gets `fix` suggested; D3 is what catches it. The issue's criterion asks for the suggestion, so it stays, at about 20 lines.

### D2 `herd init --fix "<check>"` (`herd.py`, about 20 lines)
A new option next to `--quick`, sharing its code path in `init_task`:
* refuses an empty check and a high floor (the `--quick` refusals, reused); the floor is read from the goal and the request, as the stored risk is (`init_task` reads only the goal for `--quick` today, line 585, and the goal plus request for `start.json`, line 602: the fix path uses the second);
* writes `route = "fix"` and the check as C1 (`source = "agent-proposed"`) using the standard template, so the agent adds the guard check and the human criteria as on the standard route;
* stores `models = FIX_MODELS | explicit` in `start.json`, where `FIX_MODELS = {"design": "haiku", "build": "haiku"}` and `explicit` is the keys `herd.toml [models]` sets. `read_models` gains a small helper that returns only the explicit keys. `design_problems()` and `design_line()` read `task_models()`, so the design gate follows; `routing()` changes its source label from `(herd.toml [models])` to `(fix route)` for a fix task.

`validate_task` accepts `fix` (today it refuses any route but `quick` and `standard`, line 874).

Every standard-route rule must apply to `fix`. Most sites test `!= "quick"` and include it already (`_standard`, `full_rules`, `problems`); two test `== "standard"` and must change to `!= "quick"`: the owned freeze (`_owned_marked`, line 1712) and the first-verify refusals for unlogged attacks and a missing ANSWERS.md (`verify`, line 1945). Without that change the fix route would silently skip them and would not be the measured configuration.

### D3 Diff limit (`herd.py`, about 20 lines)
The task's code files changed since `herd init` (`task_changes(root, start, changed_since(root, start["head"]))` filtered by `is_code`) and their added lines, both measured by git. `FIX_LIMIT = (5, 150)`. `verify` stores the two numbers in the evidence; when git cannot tell (`task_changes` returns None: no commit at init) they are stored as unknown and `herd done` refuses, failing closed. `problems()` refuses when either number is over:

`fix route: 5 code files, 412 added lines (limit 5 and 150). Finish on the standard route: herd cancel <slug>; herd init <slug>-std "<goal>"; herd note --late-red "<why>"`

`herd verify` prints the same numbers as a warning line once they are over, so the switch happens early (P7). The numbers come from git, not from the agent (P4). A file already dirty at init counts its added lines from the init commit once it changes again, so the count can be high, never low.

### D4 Red first on the fix route (`herd.py`, about 5 lines)
`problems()` on `route == "fix"` adds: `red.failed == 0` gives `fix route: no check failed at the first verify, so the fix is not shown to change anything`; `red.total - red.failed == 0` gives `fix route: no check passed at the first verify; add one that guards the existing behaviour (the tests of the module you change)`. The existing red-first rule (no code before red) applies unchanged. Since 0.24.16 a `herd verify --counter` that shows C1 passing with the change and failing without it, with a `--late-red` note, stands in for the first refusal. Code cannot tell that the passing check runs the tests of the changed module; the run skill asks for that, and it stays a Known limit.

### D5 Composition with rule groups (#241)
#241 (on `herd/rule-groups`, not yet pushed) gives every refusal a group name and a benchmark-only switch. The fix route adds no second switch mechanism and no per-route table:
* Version 1: every standard group applies to `fix` (D2). The new refusals of D3 and D4 form one group, `fix-route`, applied only on `route == "fix"`. That is the measured 11 of 11 configuration plus the limits.
* Leg B runs the fix route with #241's switch turning off the second-look and attack groups. If Toni keeps the lean result, a later change makes those groups skip `fix` in code, the same way they skip `quick` today.
* The leg must not switch `fix-route` off: without it the leg would measure an unbounded fix route.

If #241 merges first, the build uses its group names. If this builds first, it checks `route == "fix"` only and #241 assigns the two new refusals to `fix-route`. Whichever lands second rebases on the other's `herd.py`.

### D6 Skill text (`plugin/skills/run/`)
SKILL.md step 1 gets one sentence: a bug fix or refactor of existing code where `herd triage` prints `route: fix` takes the fix route, see `fix.md`. `fix.md` (about 6 lines): the `--fix` command, C1 is the failing check, C2 runs the tests of the module you change, the limit, and what to do when it is crossed. Everything else is enforced by D2 to D4, so the skill grows by about 7 lines; the one rule it states that code cannot check is that C2 runs the tests of the changed module.

### Size
About +50 lines in `herd.py` and +15 in `herd_triage.py`. M6's bar is `herd.py` under 2500 lines; this route does not subtract by itself. It earns its lines only if leg A shows the cost drop. What leg B could let a later change delete, if the lean fix route holds quality:
* the `quick` route, folded into a lean `fix`: the `QUICK` template, the `--quick` option and its refusals, the `route == "quick"` branches (14 route comparisons in `herd.py` today) and `plugin/skills/run/quick.md`;
* the second look for small tasks, if leg B also shows it adds nothing on the greenfield legs in a later run: `herd design-brief`, `DESIGN_BRIEF` and the ANSWERS.md refusals.
Those deletions are separate issues, each with its own leg; this design does not count them.

## Benchmark: which leg decides

All legs Haiku builder, Herd pinned with `run_leg.py --herd-tag <PR head>`, leak audit clean, plain baselines taken from the recorded runs in `examples/SUITE.md` (not re-run).

| Leg | Tasks | Arm | Decides |
| --- | --- | --- | --- |
| A | 11 small (swe-verified 5, refactor-bench 6), 1 run each; 7 hard SWE x 3 | fix route, all groups on | the route itself: passes at least 0.18.1's 9 of 11 and 6.0 of 7, at no more than $0.06 per task |
| B | same as A | fix route, #241 switch off for the second-look and attack groups | which design steps the route drops: pass count, $ per task, minutes, right-to-wrong flips against A |
| C | supermarket-route S, M, L, 3 runs | default prompt, agent free to choose | the greenfield task stays on `standard` (every run's `task.toml` says so) and no KPI is worse than 0.18.1 |

Leg B is the one that answers "which design steps to drop". Its result goes to Toni as raw data (P16); this design takes no keep or cut verdict.

## Order

1. Wait for #241 to merge, or build D1 to D4 with a plain `route == "fix"` check (D5 explains both orders).
2. D1 triage suggestion and its tests.
3. D2 init, models, `validate_task` and the two `== "standard"` sites.
4. D3 diff limit and D4 stronger red, with the verify warning.
5. D6 skill text, README route table, `docs/how-it-works.md`, CHANGELOG, version bump.
6. Legs A and C before merge (PR benchmark rule); leg B after, for Toni's decision on `ROUTE_SKIPS["fix"]`.

## Alternatives

* A. Change the default `[models] design` to Haiku for every task. Rejected: the greenfield benchmarks get their 48 of 48 with the Sonnet design, and no data shows Haiku design holds there.
* B. Pick the route from words in the request ("fix", "bug", "refactor"). Rejected: a word list (P5), dodgeable and overfitting to the benchmark prompts.
* C. Fold `quick` into `fix` now. Deferred: the issue requires `quick` unchanged, and the lean leg is the evidence that would justify one fewer route.
* D. Let the agent switch a task from `fix` to `standard` in place. Rejected: the standard design steps come before red, so a switch after red would skip them (Open Question 2).
* F. A per-route table of skipped groups (`ROUTE_SKIPS`) now. Rejected: version 1 skips nothing, so the table would be structure ahead of need.
* G. Run the `--fix` check at init and refuse one that passes. Rejected: D4 refuses the same from `red.json` (Open Question 3).
* E. Make the limit a `herd.toml` setting now. Deferred: no repository needs it yet (Non-Goals).

## Risks

* Wrong suggestion for a feature in an existing repository with no paths named: D3 refuses at done and D3's verify warning catches it after the first build verify; the cost is one wasted fix attempt.
* A real fix bigger than 150 lines (a generated file, a moved module): the refusal sends it to the standard route, slower but correct. The leg A records every run's code files and added lines so the limit can be checked against real fixes.
* An agent splits a large change into many fix tasks to stay under the limit. Not prevented in code; it costs more tasks and each one still needs a failing check.
* #241 and this route both edit `problems()` and the CLI table in `herd.py`: a merge conflict, not a design conflict (D5).
* A misroute is only caught once the code exists (D3), not at the plan: the triage suggestion is the shift-left part and it is weak by design (D1 known limit).
* Haiku design on the hard instances: the 11 of 11 Haiku-design row did not include the 7 hard instances. Leg A measures it.

## Not proven

* That Haiku design is as good as Sonnet design: 11 of 11 against 9 of 11 is one run per task, with no interval.
* That the 5 files and 150 lines limit fits real fixes: the 0.18.1 runs give at most 4 code files and 115 added lines (refactors), a small sample.
* That D1's suggestion routes the SWE instances to `fix`: their requests often name no file; D1 then still says `fix` when the repository has code, which leg A checks.
* That the fix route is cheaper than $0.06 with all groups on: that is the measured cost of the same steps through `[models]`, not of this code.

## Sources

* Issue #288 (goal, proposed shape, criteria); Toni 2026-12-02: "focus on enabling at least a triage step that makes small code changes task like bug fixes or refractors to take a cheapest path using haiku only".
* `examples/SUITE.md`, sections "Bug fixes and refactors", "Haiku as designer on small tasks", "Harder bug fixes".
* `plugin/scripts/herd.py` at d350213: `init_task` (`--quick` path and high-floor refusal, lines 582 to 588), `read_models`, `task_models`, `routing`, `design_problems`, `validate_task`, `is_code`, `changed_since`, `task_changes`, `risk_of`, `_owned_marked`, `verify`, `problems`.
* `plugin/scripts/herd_triage.py`: `extract_paths`, `floor`, `build_record`.
* `plugin/skills/run/SKILL.md` step 1, `plugin/skills/run/quick.md`.
* Regression issues #202, #214, #216, #217, #219 and PRs #206, #218, #220 (label `regression`).
* Issue #241, rule groups and `herd rules`.
