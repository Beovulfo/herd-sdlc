---
name: run
description: Autopilot a task from goal to verified evidence with minimal human input. Use when the user hands over a feature, fix or change to build end to end, or explicitly invokes Herd's run skill.
argument-hint: "<the task, one or two sentences>"
---

# Herd run: goal in, evidence out

Work the task to the end without waiting on the human. You deliver code plus **evidence** that the criteria pass. "Done" means `herd done` succeeded, not that you say so.

`herd <command>` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/herd.py" <command>`, always written in full, never stored in a shell variable, run from the project root (or the task's worktree). On Codex, first read [codex.md](codex.md).

Reference files hold the detail of a step. When a step names one, open it and read all of it before you act on that step. A summary in this file never replaces it: [quick.md](quick.md) (quick route), [docs.md](docs.md), [fix.md](fix.md), [worktree.md](worktree.md) (own worktree), [adversarial.md](adversarial.md) (every standard-route task), [pr.md](pr.md) (pull request).

## Who designs, who builds

Run `herd init` yourself (step 1) before any edit, then `herd status`: it prints `Design:` and `Build:` lines (before init, `no active task`). Quick and docs routes have no design steps.

For a package with `scripts/hook-free`, read [hook-free.md](hook-free.md) before starting.


- `Design: here`: do them yourself.
- `Design: spawn herd:herd-designer with model M`: spawn it with the Agent tool on `model` M, with `run_in_background: false` (a full name the tool rejects: pass its tier). Give it the task's slug, the request verbatim, the full `herd` command, the project (or worktree) folder, and the paths of adversarial.md, fix.md and worktree.md. Never design first or rewrite its criteria or attacks. No `run_in_background` offered, or the call returns early? End your turn; do nothing until the completion notification. Then continue at step 5.
- `Build: spawn herd:herd-builder with model M`: after step 5, spawn it (`run_in_background: false`) for step 6 with the full `herd` command, the task folder and this skill's folder. Wait for its completion notification likewise. Then do steps 7 to 9 yourself. `Build: here`: build yourself.
- A background orchestrating agent? Run `claude -p "/herd:run ..."` instead.

## Steps

1. **Intake.** Read [environment.md](environment.md). An earlier session's task, never `herd init`: finished, `herd reopen <slug>`, then step 6; unfinished (`herd status`), follow `herd resume-brief`. Otherwise pick a short slug. Trivial change (one file, no new behaviour, an existing check can fail first)? Take the quick route: [quick.md](quick.md). Docs only? Take the docs route: [docs.md](docs.md). Otherwise run `herd init <slug> "<goal>" --request "<verbatim message>"`. Pass the request verbatim. Add `--worktree` (or `--branch <name>`) when `herd.toml` has `[worktree] required = true`, the user asks for it, or other agents work in this repository: [worktree.md](worktree.md). Herd picks the route and prints `route: fix` (read [fix.md](fix.md)) or `route: standard`. `--standard` is the only override. A fix that outgrows its limit: `herd reopen --standard <slug>`. Then run `herd triage "<goal text>"`. It prints the risk floor: raise it, never lower. Ask no clarifying questions: state assumptions.
2. **Criteria.** Follow the `herd:criteria` skill, then run `herd check` and fix its warnings. Use `herd detect` for the real test command. For evidence planning with the user, see `/herd:evidence`. Then, on the standard route and before any attack, the second look: run `herd design-brief`, do what it says, and write `.herd/tasks/<slug>/ANSWERS.md`. Add no scope nobody asked for.
3. **Break it** (standard route, never skipped), before any code. Read [adversarial.md](adversarial.md) now: attack exactly what the request promises. Log all six standard attacks, each with its check, in one shell call: the first `herd verify` refuses while one has no note. Solve one tiny case by hand for `--cases`. `herd done` refuses until each one has a command that `herd verify` ran and saw pass.
4. **Red.** Run `herd verify --red` before writing code. Exit 1 names the check when one passes, ran zero tests, or no criterion has a check.
5. **Gate.** Before implementing fix or standard tasks in full Claude, call `herd:herd-reviewer` via Agent with `run_in_background: false`. Give only verbatim request, project folder and task.toml path. Wait for completion. Preserve frozen criteria. For each supported finding in order add a distinct agent-proposed criterion (id R1, then R2, with `review_of` set to the reviewed criterion ID) testing its counterexample. Demonstrate failure before fixing. Log outcomes with `herd note --decision`. Without that agent, self-review and report independent review unavailable. Risk `high`: show the criteria table and assumptions, ask one approval question, wait. Otherwise show them and continue. Always ask if the user said to confirm criteria first.
6. **Build.** On the task's branch (`herd init` creates it and switches to it; if it warns that it could not, create it yourself), tests first, minimal changes within the goal. Use Superpowers (`writing-plans`, `test-driven-development`, `subagent-driven-development`) when installed. Then try to break the result, as adversarial.md says.
7. **Verify.** Run `herd verify` once the work is done. While working, run only changed tests or `herd verify --only <id>` (writes no evidence). Never run the whole suite or a timing script yourself, even if the project says to: `herd done` runs the suite once. It prints one timed line and what needs attention. It skips an unchanged tree; use `--fresh` after outside changes.
8. **Escalate only when needed:** an irreversible action, a real trade-off, or stuck after the caps. Ask **one** question with 2 or 3 numbered options. Never stop for missing detail. If the human drops the task, run `herd cancel --reason "<their words>"`. Never cancel to get past `herd done`.
9. **Finish.** Finish docs and commit first, on the task branch if allowed; else say it is uncommitted. If the request asked for a pull request or `herd.toml` has `[pr] open = true`, follow [pr.md](pr.md): it opens the PR before the final verify. Run `herd verify`, then `herd done` with a 600000 ms timeout: it reruns the test suite. Wait; never background it. It prints the final report.

## Final report

Paste the report `herd done` prints, as written. Log each decision the moment you make it: `herd note --decision "<decision>; <reason>; <how to override>"`.

## Writing

- Answer first. No greeting, no recap, no closing offer.
- One idea per sentence, 20 words at most. Active voice.
- Short words; standard terms only, no invented abbreviations.
- Never drop not, never, no, only or except. Numbers, paths and commands exact.
- Quote command output, not "it works". Link files instead of pasting them.

## Rules

- Never weaken human criteria or checks to make them pass. If a check is wrong, say so and ask. Record a human's change with `herd note --human-change`.
- Preserve tests passing at init; never weaken any test to fit your change. Only when the request asks for that behaviour change, log `herd note --test-change "<file>::<test>: the request says '<its words>', so <why the test is now wrong>"`; `herd done` refuses otherwise. A test that contradicts your change may mean you fixed the wrong place.
- Log every finding, fix, open limit and attack with `herd note --found|--fixed|--open|--tried "..."` the moment it happens, in any step: one call each. An open limit names the criterion it leaves partly unmet, `--open --limits C1`, or `--limits none`; `herd done` refuses one on a human criterion. Resolved: `--fixed --closes N`. Notes logged together are flagged: their times mean nothing. Except attack notes: step 3.
- Never edit evidence files by hand.
- A `Herd guard` denial is final: follow its reason, never work around it.
