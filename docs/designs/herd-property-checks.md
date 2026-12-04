# Herd property checks: a requirement pinned by many seeds

Status: draft, for the design gate. Issue #246 (Layer 2 of M7 "Request coverage: a misread request cannot pass
verify"). Base: branch `herd/m7` (Herd 0.19.0 plus #312, "herd done refuses when a test the task added fails").

## Overview

A criterion can be marked `property = true`. Its check reads `HERD_SEED`, makes its own random input with the
Python standard library and checks an invariant. `herd verify` runs that check once per seed (default 20, fresh
seeds every verify), stops at the first failing seed, stores it, and runs every stored failing seed first on each
later verify. The evidence and the PR show the seeds run and any failing seed with a one-line replay command.
The property's generator lives in the task's owned folder, so it is written before any code, frozen at the first
verify, and the program can never import it.

## Problem

Evidence (issue #246 comment, M7 replay of 2026-12-04): run m6g-sm-r02 on Herd 0.19.0 scored 41 of 48. Its tool
refused valid lists on the verifier's random and cluster layouts. Its human criterion quoted "whatever its layout"
and its `coverage` claimed random obstacles, but the check ran one fixed set of layouts from the agent's own
generator. Herd today:

- `coverage_warnings` (herd.py, about line 1188) warns when a human criterion says `whatever`/`any` and the
  `coverage` text names no random inputs. That is a word list on the agent's wording (P5): m6g-sm-r02's coverage
  said "random", so the warning stayed silent while nothing random ran.
- `run_check` (line 1595) runs a criterion's check once. Nothing varies between verifies, so a generator with one
  fixed seed is tested once, however many verifies run.
- The owned folder (`.herd/tasks/<slug>/owned/`, `owned_step`, `owned_reach`) already freezes hand-solved cases
  at the first verify and refuses project code that names them, but only for `--cases` of the other-reading attack.

## Goals

- G1. `herd verify` runs a property criterion with the configured number of seeds, default 20.
  Test: `python3 -m unittest tests.test_properties.TestSeeds` (issue check).
- G2. A failing seed is stored in the evidence, and rerunning with it fails the same way.
  Test: `python3 -m unittest tests.test_properties.TestReplay` (issue check).
- G3. A stored failing seed is run first on every later verify, so a fix that only moves the failure to new seeds
  still fails. Test: `tests.test_properties.TestPinned`.
- G4. A property's generator is frozen and out of the program's reach: its files are under the owned folder, the
  owned freeze and reach check cover them with no new mechanism. Test: `tests.test_properties.TestOwned`.
- G5. Shift left: a property criterion must exist and be red before code, like every criterion (the red-first
  rule of the first verify), and a check that never reads `HERD_SEED` is refused by `herd check`.
  Test: `tests.test_properties.TestShape`.
- G6. Subtract: the `RANDOM` word check on `coverage` is removed; `property = true` is the structural signal
  that replaces it. Test: existing `tests` for `coverage_warnings` updated; `ruff check .`.
- G7. No new dependency. Test: `tests.test_layout` (stdlib-only imports, already present).

## Non-Goals

- An independent answer key (Layer 3, #247). Seeds widen sampling inside the agent's generator; they cannot
  find a layout family the generator never makes. See Not proven.
- Verbatim request coverage (Layer 1, #245).
- Shrinking a failing input (Hypothesis-style). The seed is the reproduction; shrinking costs code and time.
- Parallel seed runs. Sequential keeps `run_check` unchanged; see Risks for the time cost.
- Any rule that reads the request or the agent's text for words to decide that a property is required.

## Open Questions

1. Is a property required anywhere, or only offered? Proposal: offered, and at medium and high risk `herd done`
   refuses a standard route task with no `property = true` criterion unless `task.toml` has
   `property = "n/a: <reason>"` at top level (the `n/a:` form the attacks already use). This is the gate question.
2. Fresh seeds each verify (more inputs over a task, flips between verifies possible) or a fixed list (repeatable,
   but a builder can tune to it)? Proposal: fresh, recorded; stored failures pinned (G3) remove most flip risk.
3. Should seeds also cycle over the `readings` of an input (`HERD_READING=k`)? Proposal: no, the generator
   loops over readings itself; revisit if the benchmark shows misreads by reading.

## CUJs

1. Builder pins "whatever its layout": writes `.herd/tasks/<slug>/owned/gen_layouts.py` (reads `HERD_SEED`,
   draws grid, cluster and random layouts, checks every reachable item is served), sets on the human criterion
   `property = true`, `check = "python3 .herd/tasks/<slug>/owned/gen_layouts.py"`. First verify: red on seed 1
   (no code yet). After code: 20 seeds pass, report shows `C2: property, 20 seeds passed`.
2. Narrow code: seed 913377 makes a cluster layout the tool refuses. Verify fails `C2`, prints
   `failing seed 913377: HERD_SEED=913377 python3 .herd/...`, stores it. The builder fixes; the next verify runs
   913377 first, then 19 fresh seeds.
3. Human reads the PR: "C2 property: 140 seeds over 7 verifies, 1 failing seed found and fixed (913377)".

## Design

### task.toml

```toml
[[criteria]]
id = "C2"
text = "Plan a route whatever its layout"
source = "human"
property = true          # new: the check reads HERD_SEED
seeds = 20               # optional, 1 to 200, default 20
check = "python3 .herd/tasks/<slug>/owned/gen_layouts.py"
coverage = "..."
```

`validate` (line 966 to 994) adds: `property` is a bool; `seeds` is an int in 1..200 and only with
`property = true`. Constants `PROPERTY_SEEDS = 20`, `MAX_SEEDS = 200` next to `DEFAULT_TIMEOUT`.

### herd check (shape, before code)

For a property criterion, `herd check` refuses when the string `HERD_SEED` appears neither in the check command
nor in any file the command names that exists (tokens of the command resolved as paths from the root). This reads
code and commands, never the agent's prose (P5). It is a hint against a forgotten seed, not a proof the seed is
used; Not proven says so.

### herd verify

New `run_property(root, check, seeds, timeout, pinned)` next to `run_cases` (line 1679), same shape:

- Seed list: `pinned` (stored failing seeds of this criterion, oldest first) then fresh seeds from
  `random.SystemRandom().randrange(2**31)` up to `seeds` in total.
- Each run is `run_check` with `env = os.environ | {"HERD_SEED": str(s)}` (one new optional `env` argument).
- The criterion's `timeout_s` (default `DEFAULT_TIMEOUT`, 300 s) is the total over all seeds, as `run_cases`
  does; a timeout counts as a failure of that seed.
- Stops at the first failing seed. Result fields added to the criterion's entry in `evidence.json["results"]`:
  `property: {"seeds_run": n, "seeds": [...], "failing_seed": s | null, "replay": "HERD_SEED=s <check>"}`.
- Stored failures: `.herd/tasks/<slug>/seeds.json`, `{cid: [seed, ...]}`. A seed is appended when it first
  fails and kept after it passes, so it stays a regression check (G3). Included in `_task_sha` inputs so a lost
  or edited file shows as a change. Deleting it is refused like `owned.json` loss (`lost` list, line 2120).

The red-first rule is unchanged: the first verify must see the property fail, on any seed.

### Generator in the owned folder (reuse)

The criteria skill tells the builder to put a property's generator under `.herd/tasks/<slug>/owned/`. Then,
with no new code: `owned_step` freezes it at the first verify, a change needs `herd note --owned-changed`, which
the report lists first, and `owned_reach` refuses project code or tests that name it. `herd check` warns (does not
refuse) when a property check names no path under `owned/`, so tasks without an owned folder (quick, fix route)
still work.

### herd done and the report

- At medium and high risk on the standard route, `herd done` refuses with no property criterion unless
  `property = "n/a: <reason>"` (Open Question 1). The fix and quick routes are exempt (fix route, #288, stays
  cheap).
- `report` (line 2589 area) prints per property: seeds run this verify, total over the task, failing seeds found,
  and the replay line. The PR body's "not proven" list adds: "C2: random inputs come from the task's own
  generator; layouts it never makes are not tested".

### Skills (shrink, P4)

`criteria/SKILL.md` rule 4: replace "need generated cases of different shapes, random ones included" with one
line: "pin them with `property = true`: a check in the owned folder that reads `HERD_SEED`". `adversarial.md`
`refusal` and `other-reading` may use `--covered-by C2` (already allowed, `COVERABLE`) when C2 is a property.
Net skill text: shorter.

### Removed

`RANDOM` and its branch in `coverage_warnings` (line 222 and about 1199): the structural `property` flag replaces
it. `QUANT`/`UNIVERSAL` stay for now (they read the human's quoted words, not the agent's); #245 owns them.

## Order

1. Part 1: `validate`, `run_property`, `seeds.json`, evidence fields, `TestSeeds`, `TestReplay`, `TestPinned`.
2. Part 2: `herd check` shape rule, owned-folder warning, `TestShape`, `TestOwned`.
3. Part 3: `herd done` rule (if Q1 is yes), report and PR lines, skill edits, removal of `RANDOM`, version bump,
   CHANGELOG, README settings table.
4. Benchmark (below), once, at the end.

Each part is about 2 code files (herd.py, one test module) and merges alone.

## Benchmark that proves it

Haiku (`claude-haiku-5-5`) as builder, same Claude Code version as the recorded Herd 0.19.0 rows (2.1.335; if
`claude --version` differs, re-run 0.19.0 first, per the same-version rule):

- supermarket-route tiers S, M, L (40 stores, hidden verifier plus robustness probe, leak audit), 3 runs on the
  PR head against the recorded 0.19.0 rows; then the M7 bar: request misreads 0 of 10 runs on 2 or more M5 tasks.
- the 11 small tasks (M5 set), 1 run each, against the recorded 0.19.0 rows.

KPIs as raw data per P16: stores, bad inputs, misreads, $ per run, active minutes, seeds run per task, and how
many runs found a failing seed before `herd done`. Cheapest evidence first: replay m6g-sm-r02's recorded
generator under 20 seeds with the new runner offline; if its generator never makes a cluster layout, Layer 2
alone does not catch that run and the report says so.

## Alternatives

- Hypothesis: better generators and shrinking; a dependency, refused (stdlib only).
- Fixed seed list `0..19`: repeatable, but a builder can tune code to it; fresh plus pinned keeps reproduction.
- Herd generates the inputs: Herd cannot know a project's input shape; the generator must be the agent's.
- Keep the `RANDOM` word check: it passed m6g-sm-r02, whose coverage said "random". Removed.

## Risks

- Time: 20 runs per property per verify. A 2 s check adds about 40 s per verify (P9). Mitigation: the total
  timeout bound; `seeds` per criterion; measured once at the end and quoted in the CHANGELOG.
- Flaky passes: a fresh seed may fail on a later verify after an earlier pass. That is a real bug found late,
  not noise; the pinned seed makes it reproducible.
- A check that reads `HERD_SEED` but ignores it passes the shape rule. Only Layer 3 (#247) or a review catches it.

## Not proven

- Seeds do not widen the generator's families. If the agent's generator never makes a cluster layout, 20 or 200
  seeds still miss it. m6g-sm-r02 may be this case; the offline replay above answers it before any live leg.
- The `HERD_SEED` shape rule shows the seed is named, not used.
- Whether a required property (Q1) raises cost on the 11 small tasks beyond noise.

## Sources

- Issue #246 body and its 2026-12-04 comment (m6g-sm-r02, 41 of 48).
- `plugin/scripts/herd.py` on `herd/m7`: `DEFAULT_TIMEOUT` (92), `RANDOM`/`UNIVERSAL` (222), `validate` (966),
  `coverage_warnings` (1188), `run_check` (1595), `run_cases` (1679), owned freeze and reach (1709 to 1998),
  `verify` (2062).
- `plugin/skills/criteria/SKILL.md` rule 4; `plugin/skills/run/adversarial.md` (refusal, other-reading).
- Kiro property-based testing (kiro.dev/docs/specs/correctness), named in the issue.
