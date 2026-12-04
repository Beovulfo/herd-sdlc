# Design: an independent answer key, compared by code

Status: draft for the design gate. Issue #247, milestone M7 "Request coverage: a misread request cannot pass verify". Base: branch `herd/m7` at 52f3add (Herd 0.19.0 plus #312). No file under `plugin/` changes in this PR.

## Overview

A standard route task gets a second, independent reading of the request. A key designer (a new subagent, `herd:herd-key`, Haiku by default) gets only `request.md`, never the design, the criteria or the code, and writes a few hand-solved cases: an input file and its expected output. Code then compares, twice:

* **K1, before red.** The main designer hand-solves the key's inputs (inputs only, never the key's outputs). `herd key` compares both answers line by line. Every case where they differ is an open mismatch, and `herd verify --red` refuses while one is open.
* **K2, after build.** Every full `herd verify` after red runs the program on the key's cases with the existing case runner. A case whose output differs from the key is a failing row, and `herd done` refuses until it is settled.

A mismatch is settled only by the human or by a recorded decision that quotes the request word for word. No model judges another model's work: two readings meet only in a byte comparison.

## Problem

Run m6g-sm-r02 (Herd 0.19.0, Haiku, supermarket-route) scored 41 of 48 hidden stores. Its rule for which shelf products are reachable was wrong. Every check Herd had agreed with that rule, because one reading of the request produced all of them:

* its owned hand case was solved with the same rule;
* its own case generator shared the rule: a replay of that generator on seeds 0 to 19 over 7 layout kinds found 0 failures (#246, parked; draft design PR #313);
* its criterion quoted "whatever its layout", so the human-criteria rules passed.

The other 11 supermarket runs, reading the same request independently, read reachability right. The data says the missing layer is a second reading, not more cases from the first one. Earlier misreads of the same kind: #214 and #219.

What exists today, on `herd/m7`:

* Owned cases (`docs/designs/herd-owned-checks.md`): the designer writes `.herd/tasks/<slug>/owned/cases/<name>.in` and `.out`; `herd note --tried --attack other-reading --example "<cmd {in}>" --cases <dir>` makes `run_cases` (herd.py line 1679) run the program on each and compare whole stdout; `owned_step` freezes the folder at the first verify; `--owned-changed` notes are the only way to change it.
* The design hook (`design_hook`, line 468): a SubagentStop hook for `herd:herd-designer` writes `design.json` with the model read from the subagent's own log.
* Models (`read_models`, line 311): `[models]` accepts `design` and `build` only and refuses any other key.
* Rule groups (`RULE_GROUPS`, line 3069): every refusal has an id and a group; `rule_on` turns a group off only in a benchmark run, for ablation.
* Routes: `quick` has no attacks; `fix` runs every standard rule with Haiku as designer (`FIX_MODELS`).

The #219 second look (one model reviewing the first model's design) was a regression and is closed; this design does not bring it back (Non-Goals).

## Goals

Each goal names the test that proves it. Test module: `tests/test_answer_key.py`.

* G1 `herd key` compares the designer's answers for the key's inputs with the key's outputs and lists every input where they differ. Test: `TestCompare` (the issue's criterion 1).
* G2 `herd verify --red` refuses while a K1 mismatch is open. Test: `TestRedRefused` (the issue's criterion 2).
* G3 The key designer's model is set by `[models] design_b` (default `haiku`) and recorded by the design hook in `key.json`. Test: `TestModel` (the issue's criterion 3).
* G4 Every full verify after red runs the program on the key's cases; `herd done` refuses on a K2 mismatch that is not settled. Test: `TestBuildMismatch`.
* G5 The key designer sees the request and nothing else of the task: the guard denies it any read outside `request.md` and its own `key/` folder, and denies every other agent a read of `key/*.out`. Test: `TestKeyIsolation`.
* G6 A settling decision needs a verbatim quote of the request (at least 8 words, a substring check of `request.md` after whitespace folding) and names the side it keeps. Test: `TestSettle`.
* G7 The quick and fix routes are exempt: no key, no refusal. Test: `TestRoutes`.
* G8 (benchmark) request misreads 0 of the runs below, no other KPI worse. See Benchmark.

## Non-Goals

* No model reads or grades another model's design, criteria or code (the #219 regression).
* No word list reads the agent's text (P5). Every refusal is decided from files, hashes, exit codes and the session logs.
* No case generator, reference solver or seeded property layer (#191, #194, #246 stay parked).
* No key on the quick or fix route.
* No key cases at scale: the key is a handful of tiny cases, solved by hand.

## Open Questions

* Q1 (gate) K1 and K2 together, or one of them? The issue asks for K1 (before red, shift left, P15). The request for this design asks for K2 (after build). This design proposes both; K2 reuses `run_cases` and costs about one second per verify.
* Q2 Who settles: a recorded decision with a verbatim quote (proposed) or the human only? Human only is stricter but stops an autopilot run at every Haiku arithmetic slip.
* Q3 Number of key cases: proposed 3 to 5, at least 1 (refused below 1, capped at 8 to bound cost).

## CUJs

1. The reading differs (r02). The key's case has a shelf reachable only from one side. The designer, with its narrow rule, solves that input differently. `herd key` prints `key case shelf-side: designer line 3 "1 2 4", key "1 2 3 4"`; `herd verify --red` refuses. The designer re-reads the request, sees "whatever its layout", fixes its rule and its own answer. `herd key` prints `0 mismatches`. Red, build, done.
2. The key is wrong. Haiku miscounts a total. The designer logs `herd note --decision --key total --keep designer --text "..."` quoting "the total price of every item on the list"; `herd key` marks the case settled and the report shows both answers to the human in the PR body.
3. The program drifts after build. The designer's answers match the key, but the code takes a shortcut. K2 fails the key row at the next verify with the existing case fault text; the builder fixes the code.
4. A fix route task. `herd status` prints no Key line; nothing changes.

## Design

### 1. The key designer

* New plugin agent `plugin/agents/herd-key.md`, type `herd:herd-key`, tools `Read, Write` only (no Bash, Grep or Glob, so it cannot run or list project code). Its prompt: read the request, write 3 to 5 small cases that exercise what the request says about each input, solve each by hand, write `<name>.in` and `<name>.out` under the folder `herd key-brief` names, stop.
* `herd key-brief` prints the path of `request.md` and the key folder, `.herd/tasks/<slug>/key/`. The run skill spawns the key designer right after `herd init`, before or in parallel with `herd:herd-designer`, with the model `herd status` prints after `Key:`.
* The input format comes from the request. Herd does not pass `[[inputs]]`: the main designer writes them, so they carry its reading.
* SubagentStop hook, matcher `^herd:herd-key$`, through the existing `design_hook` entry: it writes `key.json` = `{at, model, design_b, matches, files: {name: sha1}}`, read from the subagent's own log exactly as `design.json` is. From then on `key/` is frozen like `owned/`; a change needs `--owned-changed`.
* `read_models` accepts a third key, `design_b`, default `"haiku"`. `FIX_MODELS` is unchanged; the fix route has no key.

### 2. Isolation, enforced by the guard

The PreToolUse input of a subagent's tool call carries `agent_type` and `agent_id` (spike S6, `docs/spikes/s6-subagent-agent-call.md`). The guard adds rule `key-isolation` (group `answer-key`):

* `agent_type == "herd:herd-key"`: Read allowed only for `request.md` and paths under `key/`; Write only under `key/`.
* Any other caller: a Read, Edit or Write of `key/*.out`, or a Bash command naming a `key/` `.out` path (the same token test as the owned reach check, D3 of herd-owned-checks), is denied until the first verify after red has run K2 once. Inputs `key/*.in` stay readable: the designer needs them for K1.

Cost per tool call: one string compare on `agent_type` and one path test, both inside the existing guard process.

### 3. K1: `herd key`, before red

* `herd key` lists the key's inputs and the designer's answer folder, `owned/key/` (the designer writes `<name>.out` there for each key `<name>.in`, by hand, before any code).
* It compares each pair with the owned-case comparison (lines stripped, trailing empty lines dropped) and prints every mismatch, not only the first: case name, first differing line, both lines cut to 120 characters. Exit 0 with no open mismatch, 1 otherwise. It writes `key-compare.json` = `{at, cases: {name: "match" | "mismatch" | "settled"}}`.
* `herd verify --red` (and the first verify) refuses with rule `key-open` when `key.json` is missing (`key-missing`), `owned/key/` lacks an answer for a key input, or a case is `mismatch`. Nothing runs and nothing is written, like `first-verify-attacks`.

### 4. K2: the program against the key, after build

Every full verify after red calls `run_cases(root, example_cmd, key_dir, timeout)` with the `--example` command of the latest other-reading note (the command already proven to run the program on a case file). The result is one row, `key`, in the evidence, next to the criteria. `herd done` refuses with `key-mismatch` while that row fails on a case that is not settled. `run_cases` stops at the first failing case; K2 adds a flag to run all and return every fault, reused by K1.

### 5. Settling a mismatch

`herd note --decision --key <case> --keep designer|key --text "<reason>"`. Refused unless the text holds a substring of `request.md` of at least 8 words, after folding whitespace. `--keep key` with the designer's own answer still different leaves the case open until the designer changes its answer (K1) or the code (K2). The report's first section, above the criteria table, lists every settled case with both answers, so the human reviews them in the PR. A human message in the session log that names the case also settles it (the D4 confirmation pattern of herd-owned-checks).

### 6. Rules and docs

* New group `answer-key`: "an independent reading of the request agrees with the design and the program". Rules: `key-missing`, `key-open`, `key-mismatch`, `key-isolation`. `rule_on` turns the group off in an ablation leg.
* `herd status` prints a `Key:` line on standard route tasks.
* Skill text: run skill step 2 gains one sentence (spawn `herd:herd-key`); herd-designer step 4 gains one sentence (solve the key inputs into `owned/key/`, run `herd key`). Docs: README settings table (`design_b`), `docs/how-it-works.md`, CHANGELOG, version bump.

### Cost (P9, estimates, measured by the benchmark)

* Per run: one Haiku subagent reading one request and writing 3 to 5 tiny cases, estimate 1 to 2 minutes and a few cents; the designer solving 3 to 5 more small cases, estimate under 1 minute. 0.19.0 Haiku supermarket runs cost about $0.28 and 7 minutes (v0.13.3 reference; to be replaced by the same-version rows).
* Per verify after red: one program run per key case, about 1 s for 5 tiny cases.
* Per tool call: the guard test above.
* A false mismatch (Haiku's own slip) costs one decision note. P17: a wrong result costs a second full run, so this cost is accepted, and the benchmark reports it as data.

## Order

Each part merges alone, under `herd/m7`:

1. `[models] design_b`, the `herd:herd-key` agent, the hook writing `key.json`, `herd key-brief`, `herd status` Key line (G3, G7).
2. `herd key`, K1 compare and `--red` refusal (G1, G2).
3. Settling notes and the report section (G6).
4. Guard isolation (G5).
5. K2 in verify and `herd done` (G4).
6. Skill sentences, docs, CHANGELOG, version; then the benchmark (G8).

## Alternatives

* A second look by a stronger model (#219): closed as a regression; a model judging a design rewrote it toward its own reading.
* Seeded property checks (#246): parked; the r02 replay shows a generator that shares the misread finds nothing.
* Shaping with rabbit holes (#191, #194): parked by Toni.
* K2 only: cheaper, but finds the misread after the code exists (against P15) and gives the builder a moving target.
* K1 only: catches the reading before code; misses a program that drifts from an agreed answer. Owned cases cover the designer's own cases only.
* Key on Sonnet: stronger reading, higher cost; `design_b` allows it without code change.

## Risks

* Haiku solves a case wrong: a false mismatch. Mitigation: tiny cases, the settle note, the count reported per run.
* Both readings share the same misread: no layer catches it. The benchmark measures how often.
* The request lacks an input format: the key's inputs cannot be read by the program. K1 still compares hand answers; K2 reports the case as a program error, which the designer settles by quoting the request.
* The main session copies a key output through a path the guard does not see (for example a script that globs `key/`). The guard covers named paths only, the same limit as the owned reach check.
* Added time hurts the small tasks. The benchmark compares active minutes.

## Not proven

* That a Haiku key designer reads the request differently from a Sonnet designer often enough to catch r02-type misreads; the 11 of 12 independent runs suggest it, on one task.
* That the guard sees every tool call of `herd:herd-key`; spike S6 shows `agent_type` on the Agent tool call from a subagent, and Read and Write calls are assumed to carry it too. Part 4 starts with a spike that logs a Read and a Write from a subagent on Claude Code 2.1.335.
* The cost estimates above.

## Benchmark

Run after part 6 on the PR head (`run_leg.py --herd-tag <sha>`), Haiku (`claude-haiku-5-5`) as builder, Claude Code 2.1.335, the version of the recorded 0.19.0 rows (same-version rule):

* supermarket-route, tiers S, M and L, 6 runs, hidden verifier, robustness probe, leak audit;
* the 11 small tasks of the M5 suite, 1 run each;
* baseline: the recorded Herd 0.19.0 rows on 2.1.335; the plain rows are reused, not re-run.

Bar: request misreads 0 of the runs, classified as in the M7 replay (a hidden-case failure traced to a reading of the request); no other KPI worse (stores passed, bad inputs, $ per run, active minutes). Reported as raw data per P16: gain, extra cost and minutes per run, false mismatches per run, settled cases.

## Sources

* Issue #247 (Goal, Success criteria, When done; Toni approved M7 2026-11-30), issue #246 comments (r02 replay, parked 2026-12-04), draft PR #313.
* `plugin/scripts/herd.py` on `herd/m7` at 52f3add: `run_cases` 1679, `owned_step` 1880, `design_hook` 468, `read_models` 311, `RULE_GROUPS` 3069, `verify` 2062.
* `docs/designs/herd-owned-checks.md` (freeze, D3, D4), `docs/spikes/s3-hook-inputs.md`, `docs/spikes/s6-subagent-agent-call.md`.
