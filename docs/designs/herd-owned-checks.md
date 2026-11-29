# Herd Owned Cases: designer-owned input and output pairs that bind a weaker builder

* **Author:** Toni (design by Collie)
* **Status:** Draft, revised after EGM reviews 1 and 2 (design, codebase details, implementation readiness, zoom-out)
* **Date:** 2026-11-29
* **Issues:** #190 (hand-solved example, full output), #191 (seeded cases from a designer reference), milestone 9 "Checks that bind a weaker builder"

--------------------------------------------------------------------------------

## Overview

Before any code, the designer writes a folder of cases: input files in the request's own form, each with the whole expected output. One case is solved by hand. More cases may come from a small, slow reference program and a seeded generator that the designer runs once, at design time. Herd freezes the folder and the `other-reading` attack note at the first `herd verify`. Every later `herd verify` runs the builder's program on each input and compares the whole output. A builder that reads the input more narrowly, or prints a coarser unit of output, fails a check it cannot rewrite.

**Terms.**
* Designer: the `herd:herd-designer` subagent, or the main session in the design steps (init to red).
* Builder: whoever writes product code after `herd verify --red`.
* Owned folder: `.herd/tasks/<slug>/owned/`. "Owned" means owned by the design, not by the builder.
* Case: a pair `<name>.in` and `<name>.out` in `owned/cases/`. `.in` is one input; `.out` is the program's whole expected stdout for it.
* Reference: a small, slow, obviously correct program the designer writes to produce `.out` files for generated inputs. Generator: a program that prints one input for a seed number. Both live in `owned/` so the human can read them; Herd never runs them.
* Freeze: Herd records each owned file's hash and the latest `other-reading` note at the first `herd verify`.

## Problem

Evidence from the supermarket-route benchmark (issues #190 and #191 hold the details):

| Leg | Lost | Herd checks |
|---|---|---|
| 0.3.1, Haiku builds | 22 of 288 stores: the program accepts a narrower input form than the request | all green |
| 0.3.1, Sonnet builds | 0 of 288 | all green |
| 0.14.x, Sonnet designs, Haiku builds | 6 of 18 runs print a coarser unit of output and lose all 40 stores | all green |

The hidden verifier checks points no Herd criterion pins down. Sonnet takes the safe reading by habit; Haiku takes a narrower one and writes its tests to match. Three gaps let this pass:

1. `--expect` is a substring match (`_program_fault`, `plugin/scripts/herd.py`). Output at a coarser unit can still contain the text, and a different line count is never seen.
2. Only the expected text is frozen, and only at `herd note` time (`_check_expect`). The `--example` command and its input are not: a later note replaces the command, and the builder can rewrite or pre-convert the input.
3. `recount` and `refusal` ask for separate code, but the builder writes both sides, so both can share one narrow reading. No check runs on inputs the builder did not choose.

This design closes gaps 1 and 2 in code. It closes gap 3 only when the designer adds generated cases, which the skill asks for and no code checks (Q1).

PR #189 asked criteria to state the unit of output: in 6 design-only runs, 5 of 6 then stated it, but the builder still writes the tests behind them.

## Goals

* G1: `--cases DIR` on the `other-reading` note runs `--example` once per case, with `{in}` replaced by the case's input path, and compares stdout with `.out` by the rule in Design 3. Check: `tests/test_owned.py` `test_cases_*`: an extra line, a missing line, a changed line, exit non-zero, and empty stdout each fail with the case name; an exact match, CRLF, and trailing blank lines pass.
* G2: The first `herd verify` (with or without `--red`) writes `owned.json`. A later verify, or `--only other-reading`, fails `other-reading` with `owned_fault` when an owned file is changed, added or removed, or the latest `other-reading` note differs in any field from the frozen one. Check: `test_owned_freeze_*`, one test per kind of change, and one showing a stale cached green is not reused.
* G3: The guard denies Write, Edit and the Bash writes `_written` detects on `owned/` and anything under it once `owned.json` exists, and allows them before. Check: `test_guard_owned_*`.
* G4: Verify fails `other-reading` when a line added since the task start, in a file outside `.herd/`, contains the task's exact `.herd/tasks/<slug>/owned` path or the file name of a case, or when the `--example` command names a path under `owned/` other than through `{in}`. Check: `test_owned_reach_*`.
* G5: On the standard route at medium and high risk (tasks whose `start.json` has `"owned": 1`), `herd done` refuses an `other-reading` note without `--cases`, or with a folder of no case. Check: `test_owned_required_*` (low risk passes with `--expect`; an old task without the marker keeps today's rule).
* G6: An owned change after red is shown, with its reason, as the first line of the report under "Changed after red". At high risk `herd done` refuses until the reason's text appears in a human message of the session log (the reader `herd init` uses for the `/herd:run` message); a note alone does not count, since any caller can log one. Check: `test_owned_changed_*`.
* G7: adversarial.md, the run skill and the designer agent tell the designer to write the cases by hand before any code (#190), and how to add generated cases from a reference (#191); the word budgets hold. Check: `TestBudgets.test_skill_word_budgets` and `test_owned_docs` (adversarial.md names `--cases`, `{in}`, `owned/cases`; herd-designer.md step 4 names the owned folder before the attacks).
* G8: No benchmark domain words in new text, checked per sentence like `NEW_TEXT` in `tests/test_design_units.py`, with Herd's own "standard route" and "quick route" allowed. Check: that test, extended.
* G9: Benchmark: a 6-run supermarket-route leg on `claude-haiku-5-5` (tiers S, M, L) against the 0.14.14 leg: stores (mean, sd), bad inputs, $ per run, active minutes, runs fully valid, and runs losing points to an output-unit or input-form reading. No KPI worse beyond noise; differences within noise are raw data for Toni (P16). Check: the table on each PR.

## Non-Goals

* Proving the reference or the hand answer is right. They are the designer's claim; the report shows them as such.
* Checking that generated cases include edge shapes. Herd cannot tell an edge shape from file content in general (P5). The skill asks for them.
* Hiding expected outputs from the builder. Reading them tells the builder what the request means.
* A new attack or a `herd oracle` command. Herd never runs the reference: the designer runs it once and the outputs are frozen, which binds the builder the same way at no cost per verify.
* A tolerant compare. Each case must have one right output; if the request allows several orders, the designer picks inputs with one.

## Open Questions

* Q1: Should generated cases be required (a minimum count) at medium or high risk? Not in this design; G9 reports the gain per PR and Toni decides (P16).
* Q2: Does the PreToolUse hook input say which subagent runs a command (`agent_type`)? If it does, the guard can also deny `--owned-changed` from `herd:herd-builder`. Spike before building G6; G6 does not depend on it.

## CUJs

1. Designer, medium risk. After the criteria and the second look, it writes `owned/cases/hand.in` exactly as the request describes the input, solves it by hand into `hand.out`, and logs `herd note --tried --attack other-reading --check "<readings test>" --example "python3 prog.py {in}" --cases .herd/tasks/<slug>/owned/cases "two readings: ..."`. `herd verify --red` fails the example (no program yet) and writes `owned.json`. The builder's coarser output fails with "case hand: expected 7 lines, got 3; first difference at line 2: expected 'a 1', got 'a 1 3'".
2. The builder tries to edit `hand.out`: the guard denies it. It logs a new other-reading note with another command: verify fails other-reading with "the other-reading note is frozen since the first herd verify: changed --example". It hard-codes the answer for `hand.in`: G4 fails ("prog.py names .herd/tasks/").
3. Designer, high risk. It writes `owned/gen.py` (seed to input; the first seeds are edge cases: empty, one entry, duplicates, an input with no valid answer, the largest the reference solves in about a second) and `owned/ref.py` (brute force, standard library only, calls no project code), runs them once to write `owned/cases/s0.in` to `s19.out`, and logs the same note. Verify reports the first failing case, its input and both outputs.

## Design

### 1. The freeze

* New tasks get `"owned": 1` in `start.json` at `herd init`. Tasks without it keep today's rules (no `owned.json`, `--expect` accepted): `legacy` means pre-0.4.0 and cannot mark this.
* At the first verify of a marked task, the one that writes `frozen.json`, Herd always writes `owned.json`, empty folder or not: `{"files": {relpath: sha}, "note": <latest other-reading note without "at">}`. Hashes reuse `_file_sha`. `owned.json` joins `GUARD_STATE`, the lost-state list and `STATE_ERRORS`: missing or unreadable once `red.json` or `evidence.json` exists means lost.
* Every verify and `verify --only other-reading` recompute it. A difference fails `other-reading` with `owned_fault`, one text per kind: "owned file changed: P", "owned file added: P", "owned file removed: P", "the other-reading note is frozen since the first herd verify: changed --F". This is a new verify-time check; `_check_expect` refuses at note time and stays as it is for `--expect`.
* `_verify_inputs` adds the hash of `owned.json` and the current owned hashes, so `unchanged_evidence` and `_stale` see an owned edit that slipped past the guard (the content ids skip `.herd/`).
* `herd note --owned-changed "<reason>"` is a standalone note. It is refused before the freeze and when nothing changed. At the next verify, the state then current is re-frozen and the reason recorded on it; a change made after the note fails again. It is the only reason flag for owned state; `--expect-changed` stays for `--expect` on low risk and old tasks.

### 2. The guard

`_protected` adds: a path equal to or under `.herd/tasks/<slug>/owned` is protected when `.herd/tasks/<slug>/owned.json` exists. That covers `rm -rf`, `mv` and writes at any depth. Bash detection reuses `_segments` and `_written`; `perl -i`, `python -c` and scripts are not seen, so the hash check in section 1 is the rule and the guard only an early, clear denial (P4). Removing `owned.json` opens the guard but makes the state lost. Cost: one `exists()` per guarded path.

### 3. Running the cases (#190)

* `--cases DIR` goes with `--example` on `other-reading`. `herd note` refuses when DIR is not under the task's `owned/`, holds no `.in`, an `.in` has no `.out`, a file is not UTF-8, or the command has no `{in}`. `--cases` and `--expect` together are refused.
* For each case, by name: `{in}` becomes the shell-quoted path from the project root; `run_program` runs it; the note's timeout is the total for all cases, and a case started with less than 1 s left fails as a timeout. Compare: both sides split with `splitlines()`, each line stripped at both ends, trailing empty lines dropped. Faults, first failing case only: "case N: exit C, needs 0", "case N: printed nothing on stdout", "case N: expected A lines, got B; first difference at line K: expected 'x', got 'y'" (each line cut to 120 characters), "case N: timeout after Ts". The output tail holds the input and both outputs, each cut to 20 lines.
* The case is threaded through the existing places: `PROGRAM_FLAGS`, the `_run_programs` cache key, `missing_programs` and `REQUIRED_PROGRAMS` (they demand `expect` on other-reading today), the `attack_problems` keys, `_note_command` and the USAGE line.
* `.herd/` is ignored by git, so the report lists the case names and hashes, and prints the hand case (`.in` and `.out`, 20 lines each) for the PR body.

### 4. Generated cases (#191)

No new code beyond section 3. The skill tells the designer, at high risk and whenever the request has a quantifier over inputs, to write `owned/gen.py` and `owned/ref.py`, run them once and add their pairs to `owned/cases/`, named by seed. Herd freezes them like the hand case. The reference uses the standard library only and calls no project code; Herd cannot check that, so the report lists `gen` and `ref` as the designer's claim. `recount` and `refusal` stay; a generated case set can be their `--covered-by`-style evidence only through other-reading, so their rules are unchanged.

### 5. Skill text

* adversarial.md, `other-reading`: replace the `--expect` sentences with the owned folder, `--cases` and `{in}`, "solve one case by hand before any code", "the folder is frozen at the first verify; a change needs `--owned-changed`". Add two sentences for generated cases (section 4).
* herd-designer.md step 4: "write `owned/cases` first, then log the attacks". The run skill step 3 sentence on `--expect` names `--cases`.
* Budgets in `TestBudgets` hold without cutting content; if one does not, raise it in the same PR and say why.

### 6. Decisions from EGM review 2

* D1 Guard and a wrong answer: a `--owned-changed` note opens the guard on that task's `owned/` until the next full verify. The guard compares the latest `--owned-changed` note's time with the freeze time recorded in `owned.json`.
* D2 Re-freeze: the snapshot is taken at the first full verify after the note, not at note time; `--only` and `--red` after the first verify never re-freeze. `_verify_inputs` adds `owned-changed` notes to its `read` list, so the cache cannot return the old failing evidence.
* D3 G4 scope: only lines added since the task start, in text files outside `.herd/` whose suffix is not `.md`, `.rst` or `.txt`; binary files are skipped; unmarked tasks are exempt. Match: the exact `.herd/tasks/<slug>/owned` path or a case file name. In the `--example` command, shlex tokens that resolve under `owned/`, other than `{in}`, count too. Fault text: "<path>:<line> names the owned cases". Herd's own tests use other slugs, so building this in herd-sdlc does not trip it.
* D4 G6 tie: each `--owned-changed` note needs its own confirmation, a human message in the session log, sent after the note, that contains the note's reason. "Changed after red" is the first section of `report()`, above the criteria table.
* D5 G5 forms: on marked tasks at medium and high risk, `--cases` is required with `--check` or `--covered-by` (the readings test). `n/a:` stays allowed only when the task has no inputs, as today; it needs no cases.
* D6 Timeouts: the note parser takes floats (`float(opts["timeout"])`), so tests use `--timeout 0.5` with a program that sleeps 1 s.
* D7 Quick route: no attacks, so no `owned.json`; the lost-state rule for `owned.json` applies to standard-route tasks only.

### Cost (P9)

* Per tool call: one `exists()` in the guard.
* Per verify: hashing a few small files, and one program run per case (20 tiny cases: about 1 to 3 s).
* Per task: the designer writes 2 files at medium risk and about 22 at high risk, plus 2 programs. Extra design tokens are welcome when they raise correctness (P16, P17); G9 measures them.

## Order

1. #190: sections 1, 2, 3 and the hand-case part of section 5. One PR: herd.py, `tests/test_owned.py`, skills, docs, version bump, CHANGELOG, benchmark leg.
2. #191: section 4 and its skill text, on top of 1. One PR, version bump, benchmark leg.

## Alternatives

* A1: `--expect` compares the whole output when the text has several lines. Rejected: it changes old notes' meaning and leaves the command and input unfrozen.
* A2: A `herd oracle` command that runs gen and ref at every verify. Rejected in review: seeds are fixed, so the outputs never change; it adds a subcommand, five fault kinds, a compare hook that can be vacuous (`--compare true`) and seconds per verify, for the same binding.
* A3: The cases as a criterion kind in `task.toml`. Rejected: the builder edits `task.toml`.
* A4: Herd generates edge inputs itself. Rejected: Herd does not know the input format; a general generator would overfit to the benchmark.
* A5: Freeze every attack note after red. Rejected: the skill lets a later note fix a wrong command for the other five; only other-reading carries designer-owned answers.

## Risks

* R1: The hand answer or the reference is wrong, and a correct builder fails. The fault names the case and line; `--owned-changed` fixes it; G6 shows the reason, and at high risk the human confirms.
* R2: A builder logs `--owned-changed` itself to re-freeze a rewritten answer. Code cannot tell designer from builder in one session (Q2). G6 makes it the report's first line and, at high risk, a stop until the human's own message states the reason. At medium and low risk it is only shown in the report.
* R3: The reference shares the designer's narrow reading. Then the cases bind the builder to it. The designer runs on Sonnet by default (`[models] design`); P17 says correctness first.
* R4: The builder special-cases the hand input. G4 catches a program that reads the case files; generated cases make special-casing every input costly.
* R5: The designer runs `herd verify` before writing the cases, and the guard then denies them. The skill orders the steps; `--owned-changed` covers a late fix.

## Not proven

* That the cases reduce lost points on the benchmark: G9 measures it.
* That generated cases include edge shapes: only the skill asks.
* That a program cannot pass one hand case by matching its content (no path named), or that builder tests do not copy `.out` as a fixture. Generated cases make this costly; nothing checks it at medium risk.
* That G4's text search catches every way a program can reach the cases (an encoded path is not seen).

## Sources

* Issues #190, #191; PR #189.
* `plugin/scripts/herd.py`: `PROGRAM_FLAGS`, `REQUIRED_PROGRAMS`, `_program_fault`, `run_program`, `_run_programs`, `_check_expect`, `missing_programs`, `attack_problems`, `_verify_inputs`, `unchanged_evidence`, `_stale`, `GUARD_STATE`, `_protected`, `_written`, `_file_sha`, `verify`.
* `plugin/skills/run/adversarial.md`, `plugin/agents/herd-designer.md`, `tests/test_design_units.py`.
* EGM review 1, 2026-11-29: design, codebase details, implementation readiness and zoom-out reviewers.
