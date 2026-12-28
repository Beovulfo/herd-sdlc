# How Herd works

The detail behind the [README](../README.md): the problem, each step of a run, models, settings and benchmark notes.

## The problem

Most agent workflows ask people to write long requirement lists, then trust the agent when it says "done". Herd flips that: you give a goal and, if you like, success criteria; the agent returns the code and **evidence** (command output, commit SHA, timestamps). You review evidence, not process.

- **Done means proven.** `herd done` refuses to finish until every check passes, with evidence newer than the last edit and the run rules met. A session can still end before `herd done`; `herd status` says what is still open, and `herd supervise` (below) checks from outside the session. A test file the task added or changed is run by `herd done` on its own (only those files, never the suite) with the repository's test command: `[test] command` in herd.toml, else the python test command of `herd detect` (pytest). One with a failing test is refused, and the refusal names it. A runner that cannot start, such as a pytest that is not installed, is a warning on stderr, not a refusal (issue #330).
- **Your words stay yours.** Criteria you write are quoted verbatim and never weakened. When the request lists them under a `Success criteria`, `Acceptance criteria` or `Expected` heading, `herd done` refuses while a sentence of one is in no human criterion, so the cases an item names are not dropped. An `Expected` section of a bug report ends at its next section (Environment, Your project, Screenshots, Additional context), so "- OS: Mac" is not a criterion.
- **Caveats surface early.** The agent must try to break its own work and log what it finds.
- **Light.** A small Python CLI on the standard library, no dependencies, plain-text task files.

Herd only asks you something when an action is irreversible or a real trade-off needs a human.

## Quickstart notes

CI tests Python 3.13, and also 3.11 and 3.12 when code changes. For a trivial change, say "quick fix". To plan how to prove a change for your project type, run `/herd:evidence`. With no `[regression] command`, it drafts up to 5 critical user journeys and their failure variants for you to confirm, and steers integration checks to real services and end-to-end checks to seeded, hermetic tests that wait for a condition instead of sleeping.

Criteria test each threshold in the request at, just below and just above it, as given and expected values, and a failing check prints expected and actual. Generated-case attacks pair each property with one that rules out the trivial answer, print the seed and shrink a failure to its smallest case.

## The run

The execution platform provisions the customer's environment. Herd checks declared prerequisites
at intake and reopen, and the read-only `herd preflight` lists command proposals without running
them. See [the environment contract](environment.md).

One checkout holds one open task, named by `.herd/active`. Init, cancel, reopen and the last step of `herd done`
take turns on `.herd/lifecycle.lock`, so an overlapping second init is refused, `herd done` never completes a
cancelled task (also one cancelled while done runs its checks), and done clears `.herd/active` only when it names
the task being finished. The TLA+ model in `tests/tla/` checks these rules on every interleaving (issue #431).

Test files that existed at `herd init`, and test files written before the red run (copied to `red-tests.json` at the
first verify), are guarded at `herd done`: a removed or changed check line or an added skip refuses unless
a `herd note --test-change` explains it (issues #420, #439). The note names each changed test, quotes at least four words in a
row of the request that touch what that test checks, and says why the test is now wrong; repeating the task's title is not
enough (0.24.20). A skip counts only as code, not as text in a string. A test the task wrote before red may also have been
wrong itself: `herd done` then asks for the `herd-judge` subagent, on the design model. `herd judge-brief` runs the
original on the finished work, in a copy; if it fails, the judge says whether the test or the code is wrong, and only
`test-wrong` lets the change stand. The verdict is read from the judge's own log (`judged-tests.json`). Every report ends with what Herd does not check:
whether it is worth building, UI and UX, maintainability and security, plus the changed `[floor] high` files (#426).
A `herd note --fixed` with `--check` is run by every verify, and `herd done` refuses while it fails (#423). The
`typecheck` and `build` commands of `herd.toml` `[environment]` run at every verify too, not red first; `herd done`
refuses while one fails (#428).
A check whose status flips between two verifies of the same work is marked flaky, and `herd done` refuses it until a
`herd note --fixed "<id>: <the cause>"` (#421).
`herd verify --counter` runs every check in a copy with the task's code put back as at `herd init`; a check that still
passes there does not show the change, and at high risk `herd done` refuses it (#422). On the fix route it can also
stand in for the red run when the code came first: C1 must pass in a copy with the change and fail in one without it,
and a `--late-red` note must say why.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/workflow-dark.svg">
  <img src="../assets/workflow.svg" alt="How a Herd task runs: criteria, plan attacks, red first, build, break it, herd verify, herd done; guard hooks around the agent; herd supervise around it all">
</picture>

That is the standard route. Intake (`herd init`) sets the risk floor and the branch (`herd/<slug>`, or `--branch`; opt-in: its own
worktree). A trivial change takes the quick route and a docs-only change the docs route: criteria with checks and red
first, but no design and no attacks. A bug fix takes the [fix route](#the-fix-route). `herd pr` (opt-in) opens the
pull request with the evidence.

`herd init <slug> "<goal>" --branch <name>` puts the task on a branch of your choice instead of `herd/<slug>` (for a repository that enforces a branch naming rule); the name is stored in the task folder and `herd pr` pushes it. `herd init` records your request itself: the text of your latest `/herd:run` message in the session log. `--request` counts only when there is none; a differing one is kept as a decision note.

Every criterion has a `check`, a shell command where exit 0 means pass. Before any code, the agent also logs six standard attacks, so they shape the design. On the standard route the first `herd verify` refuses while one has no note. For `recount`, `refusal` and `other-reading`, `--covered-by <criterion id>` reuses a criterion's check instead of a second test.

The agent also writes its hand-solved cases before any code: `owned/cases` holds `<name>.in` and `<name>.out` pairs (issue #190). `herd note --tried --attack other-reading --example "prog {in}" --cases <folder>` runs the program on each input and compares its whole stdout with the `.out` file, line by line; the first failing case is the fault. The folder and the other-reading note are frozen at the first `herd verify`: a change fails the attack, and `herd note --owned-changed "<reason>"` re-freezes it at the next full verify, shown first in the report. The program must not name the owned folder or a case file. At low risk, `--expect` (one expected text) still works in place of `--cases`. The checks run once before any work and should fail: `herd verify --red` exits 0 when every check fails, and 1 when one already passes, ran zero tests, or no criterion has a check. The first verify itself refuses, before anything is written, a failing check that could not run at all (`Operation not permitted`, a failed `mktemp`, a command the shell cannot find, an import that found only a folder: rule `red-broken-check`) and an other-reading note with no `--example`, or with no `--cases` at medium and high risk (0.24.19), because both are frozen from then on (0.24.15). `herd done` refuses a passing check that ran zero tests or skipped every test, a task with no criterion proven, a quick task whose passing check did not fail at the first verify or changed after it (unless a `--late-red` note says why), and a `red.json` or `frozen.json` that changed or went missing after the last verify (issues #410, #411, #414). `herd status` prints `verified:` while `herd done` has not passed yet, `done:` only after it, and `not done:` with every refusal `herd done` would give except the regression suite run (issue #418). `herd verify` runs no check when the work, `task.toml` and the attack notes are unchanged since the last full run; `--fresh` runs them all.

Each verify records how long every criterion and attack check took (`seconds` in `evidence.json`). The report shows each criterion's time as `(N s)`, and `herd verify` prints the total and names any check over 60 s. The time is evidence only: it never fails a criterion.

A limit logged with `herd note --open --limits <criterion id or none>` gets a number. `herd done` refuses while an open note limits a human criterion (rule `open-limits-human`). Once it is resolved, `herd note --fixed --closes N "text"` closes it: it leaves "Not proven" in the final report and the PR, and shows under "Caveats" as closed.

Untrusted input is refused, not tolerated: contradictory entries, or a broken entry that could change a requested answer, end in an error, not a warning with exit 0. The agent then builds, tries to break the result and verifies. No second model reviews the change: bugs outside the attacks and criteria are not caught.

The run skill and the agent descriptions ask for `run_in_background: false`, which runs the designer and builder subagents in the foreground where the Agent tool offers the parameter. Interactive sessions by default offer no such parameter and run the spawn in the background, even when the model sends `false` (spike S7, [`docs/spikes/s7-interactive-spawn.md`](spikes/s7-interactive-spawn.md)). No hook holds the session while a background subagent runs: the wait for the completion notification comes from the run skill, which ends the turn. When the parameter is not offered, the run skill says to spawn, end the turn and wait. An orchestrating agent (a subagent that is handed a Herd task) sends the same call: `run_in_background: false` too, plus `agent_id` and `agent_type` in its hook input (spike S6, [`docs/spikes/s6-subagent-agent-call.md`](spikes/s6-subagent-agent-call.md)). A nested `/herd:run` that ends in a `herd done` refusal for a missing design is not proven to work; the route proven to work is to start a headless `claude -p "/herd:run ..."` session in the project and take its result.

`herd done` writes the evidence report. With `herd pr` (opt-in) that report is the pull request description; Herd never merges. Once the PR exists, every `herd verify` rewrites that description from the latest evidence (body only; a failed `gh` call is one warning line). Lines after Herd's footer line, such as `Closes #N`, are kept, also by `herd pr` and `herd done`. A ready request (no `--draft`) makes the PR ready for review only when its checks are green: `herd pr` reads them with `gh pr checks` (the `name`, `state` and `bucket` fields). A red check keeps or turns the PR a draft and `herd pr` exits 1 naming the check. A running check keeps it a draft. A draft Herd made for red or running checks is marked ready by Herd itself once every check is green: on the next `herd pr` or `herd verify` (state file `pr-ci-draft`). A draft asked for with `--draft`, or made by a person, stays a draft. A repository with no CI is marked ready as before (issue #325). `herd pr --draft` opens a draft and `--milestone NAME` sets the milestone, on a new or an open PR; a flag left out changes nothing, and any other flag is refused before anything is pushed. During a task the guard denies `git push` and names `herd pr` instead.

## Models

On the standard route Herd designs on one model and builds on another. The defaults are Sonnet for design and Haiku for the build. Change them in `herd.toml` at the project root:

```toml
[models]
design = "sonnet"   # criteria, the "be specific" second look, the six attacks, the first verify
build = "haiku"     # the code
```

Each takes a tier (`haiku`, `sonnet`, `opus`) or a model name, and matches any model id that contains it. The values are read at `herd init`. `herd status` prints both and says what runs in your session and what in a subagent. When your session's model is the `design` model, it designs itself. `herd done` refuses a design that was not made on the `design` model.

Set `review` in the same table to request a separate reviewer model. Leave it out to use the host's default reviewer. Herd records the request at init and flags a mismatch with the model reported by the host. This is diagnostic. The same finding still requires its linked check. See [Codex review setup](codex.md#independent-review) for the corresponding host settings.

The design/build split is for the full plugin on Claude Code. Codex (full or hook-free) designs and builds in the current session: there is no model split, and the model is not checked. The hook-free Claude Code edition runs design and build in one Sonnet session: new tasks record `sonnet` for both, and `[models]` is ignored. Herd cannot see the session model without hooks, so that rule is by instruction only; `herd status` says the session must run on Sonnet. The fix route runs on Haiku for both, unless an explicit `[models]` key in `herd.toml` says otherwise.

## Settings

All optional, in `herd.toml` at the project root. Without it, Herd uses these defaults.

| Table | Default | What it does |
| --- | --- | --- |
| `[floor]` | `high`: `migrations/**`, `auth/**`, `billing/**`, `herd.toml`; `medium`: `api/**`; any other path is medium | Risk floor by path; a high floor means one approval question and no quick route |
| `[models]` | `design = "sonnet"`, `build = "haiku"` | Which model designs and which builds on the full plugin ([Models](#models)) |
| `[worktree] required = true` | off | Every task starts in its own git worktree |
| `[pr] open = true` | off | Herd may push the task branch and open its pull request |
| `[docs] code` | none | Globs of documentation files that are behaviour (prompts, skill files): a docs task may not change them ([The docs route](#the-docs-route)) |
| `[environment]` | no requirements declared; strict validation when declared | Checks required tools on PATH and relative paths; see [environment contract](environment.md) |
| `[test] command` | off: the python test command of `herd detect` (`uv run pytest` with a `uv.lock`, else `pytest`) | The command that runs an added or changed test file in `herd done`; pytest when a word of it is `pytest` (e.g. `uv run pytest`) |

All settings: [Settings](https://github.com/Beovulfo/herd-sdlc/wiki/Settings).

## The fix route

A bug fix or a refactor of code that already exists takes the fix route (issue #288). `herd init <slug> "<goal>" --request "<message>"` picks the route itself (issue #301): it runs the same check as `herd triage`, fix when the repository tracks code and no floor rule matched, and reads the repository's structure, not the words of the request. The route line says `route: fix (from triage: ...)` or `route: standard (...)`. A fix task's C1 is written by the agent in `task.toml`: the check that must fail at the first verify; C2 is the tests of the module you change. Design and build both run on Haiku (an explicit `[models]` key in `herd.toml` still wins), and `herd status` says `(fix route)`. `--standard` is the only override: it makes a standard task, and records a decision note when triage suggested fix. `herd init --fix "<check>"` still starts a fix task with a given C1.

Three refusals sit in the rule group `fix-route`. `herd done` refuses when the change has more than 5 code files or 150 added lines since `herd init` (counted by git; docs, tests, config, images, binary files and data files under `docs/` do not count), and `herd verify` warns once it is crossed. It also refuses a first verify with no failing check. A first verify with no passing check is refused by `herd verify` itself, before red.json is written, so the task can add a guard (the module's tests without the new test) and verify again; with a regression suite at `herd done` (a recorded or lazy baseline) the suite is the guard and no passing check is needed (0.24.13). The limit comes from the 0.18.1 runs, where refactors touch at most 4 code files and 115 added lines. Past the limit, `herd reopen --standard <slug>` turns the fix task into a standard task in place: the criteria, red, frozen and evidence files stay, and the design model already used stays after a red run. The quick and standard routes are unchanged.

## The docs route

A change to documentation only takes the docs route (issue #227): `herd init <slug> "<goal>" --docs "<check>" --request "<message>"`. The agent chooses it; code confirms it. The task has no design step, no second look, no six attacks and no `inputs`, and it may have several criteria. Red first stays: `herd done` refuses when no check failed at the first verify. The route is kept in `start.json`, so editing `task.toml` cannot leave it.

Every `herd verify` reads the changed paths since `herd init`, deleted files included. A docs task may change Markdown, reStructuredText and AsciiDoc files and images. Anything else refuses `herd done` in the rule group `docs-route`: code, config, tests, a file under a dot-folder (`.github/`), an agent instruction file (`SKILL.md`, `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`), or a path that `herd.toml` `[docs] code` lists. When the changes cannot be told (no commit at `herd init`), it refuses too. `herd reopen --standard <slug>` turns a docs task that needs code into a standard task in place. Code changes keep the quick, fix and standard routes and their red-first rules.

## Rule groups

Every refusal Herd makes is named once, in a table in `herd.py`, and grouped (evidence, red first, human criteria, attacks, second look, owned cases, guard, commit, fix route, docs route, request spec). `herd rules` prints the table; `herd rules --names` prints the group names.

A benchmark run can turn one group off to measure what it is worth: `HERD_BENCH_RUN=1 HERD_BENCH_RULES_OFF=<group>`. `run_leg.py --rule-off <group>` sets both. Outside a benchmark run the switch is ignored, so a normal session behaves as before.

## Mutation testing

A green suite shows the tests pass, not that they would fail on a bug. Mutation testing changes the code (flips a comparison, drops a branch, swaps a string) and reports each change no test catches. It is local and opt-in, not in CI: a run takes minutes per group.

```sh
python3 tests/mutate.py guard                 # or done, verify, triage
python3 tests/mutate.py guard DIR NAME ...    # only these mutants, in DIR (names as printed)
```

It runs [mutmut](https://github.com/boxed/mutmut) 3.9.0 through `uvx` (`uvx --with pytest mutmut==3.9.0`), so nothing is added to the project. The script copies the repository to a temporary folder, limits mutation to the group's functions and test modules, runs `mutmut run`, and prints a summary and one line per surviving mutant with its line in the source tree. The source tree is never changed.

| Group | Functions mutated | Test modules |
| --- | --- | --- |
| `guard` | `herd.py`: `guard`, `_deny`, `guard_root`, `guard_config`, `_shell_text`, `_segments`, `_target_hit`, `_has`, `_rule_hit`, `_written`, `_protected` | `test_herd_guard`, `test_designer`, `test_guard_mutants` |
| `done` | `herd.py`: `problems`, `attack_problems`, `missing_programs` (what `herd done` refuses on) | `test_herd_cli`, `test_attack_commands`, `test_example_expect`, `test_content_fresh`, `test_other_reading`, `test_harness_rules`, `test_herd_quality`, `test_done_mutants` |
| `verify` | `herd.py`: `verify`, `verify_only`, `_verify_inputs`, `unchanged_evidence` | `test_herd_cli`, `test_verify_cache`, `test_attack_commands` |
| `triage` | all of `herd_triage.py` | `test_herd_triage` |

Why a script and not only mutmut's own settings: mutmut has no setting that limits it to some functions, and mutating all of `herd.py` makes a 45 MB module that takes minutes to compile in every test process. The script wraps every other top-level block of `herd.py` in `# pragma: no mutate start` / `end` in the copy only. mutmut also names a module by its path, so the copy moves `plugin/` to the top (the tests import `scripts.herd`).

`test_herd_guard`'s `test_guard_is_fast` is left out: mutmut's own overhead breaks its time limit.

Measured on 2026-11-28 (10-core Mac): triage 50 s, guard 11 min, done 29 min; verify (1174 mutants) did not finish in 90 min, so its results are a sample.

Limits: mutmut runs, for each mutant, only the tests that called the mutated function in its own process. A test that reaches the function only through a `herd.py` subprocess still sees the mutant but is not picked for it, so a mutant counted "no tests" may be caught by a subprocess test.

## Benchmark

Herd 0.19.0 against 0.18.1 on Claude Code 2.1.335 ([SUITE.md](../examples/SUITE.md)): correct runs 5 of 6 against 5 of 6 on supermarket-route, 6 of 6 against 6 of 6 on bus-transfer, 29 of 33 against 30 of 33 on 11 small tasks, 17 of 21 against 18 of 21 on 7 hard tasks. No significant difference.

Cost per run: 79 percent lower on the small and hard tasks (fix route, Haiku only; 0.18.1 used a Sonnet designer). About the same on supermarket-route and bus-transfer: +6 and -19 percent, within noise.

| Measure (strict scoring) | $\color{green}{\text{Herd 0.18.0 (Sonnet design + Haiku build, 3 runs)}}$ | Sonnet + Herd 0.14.14 (3) | Sonnet, no plugin (6) | Haiku, no plugin (3) | Opus, no plugin (3) |
| --- | --- | --- | --- | --- | --- |
| Valid stores, of 48 | $\color{green}{\text{48.0 ± 0.0}}$ | 48.0 ± 0.0 | 23.8 ± 26.1 | 21.7 ± 16.6 | 7.7 ± 6.6 |
| Runs with every store valid | $\color{green}{\text{3 of 3}}$ | 3 of 3 | 2 of 6 | 0 of 3 | 0 of 3 |
| Bad inputs handled, of 6 | $\color{green}{\text{6.0 ± 0.0}}$ | 6.0 ± 0.0 | 4.3 ± 0.8 | 5.0 ± 1.0 | 4.0 ± 1.0 |
| Cost per run | $\color{green}{\text{\\$0.51 ± 0.05}}$ | $1.17 ± 0.24 | $0.52 ± 0.04 | $0.13 ± 0.07 | $2.51 ± 0.26 |
| Active minutes per run | $\color{green}{\text{9.3 ± 0.3}}$ | 26.3 ± 8.3 | 9.9 ± 5.5 | 9.9 ± 4.0 | 12.6 ± 1.5 |

0.18.0 is v0.15.0 plus the 0.16.1 and 0.16.2 guard fixes. v0.15.0, 9 runs: 48.0 ± 0.0 stores, 9 of 9, 6.0 ± 0.0 bad inputs, $0.50 ± 0.10, 9.5 ± 1.0 min.

Mean ± sd. Fully correct: every store valid.
Limits: 0.18.0 table: one task, 3 to 6 runs per leg, Claude Code 2.1.332. Control: six runs per cell, Claude Code 2.1.335.

Per-run data: [Benchmark wiki](https://github.com/Beovulfo/herd-sdlc/wiki/Benchmark). Method: [BENCHMARK.md](../examples/supermarket-route/BENCHMARK.md).

### Earlier: with and without Herd

A supermarket route optimizer, 6 runs per arm, mean ± sd.

| Measure | Sonnet + Herd 0.3.1 | Sonnet, no plugin | Haiku + Herd 0.12.1 (real hooks) | Haiku, no plugin |
| --- | --- | --- | --- | --- |
| Valid stores, of 48 | 48.0 ± 0.0 | 45.2 ± 4.8 | 47.3 ± 1.6 | 41.7 ± 2.7 |
| Bad inputs handled, of 6 | 6.0 ± 0.0 | 3.5 ± 0.5 | 6.0 ± 0.0 | 4.3 ± 2.0 |
| Cost per run (USD) | 0.61 ± 0.09 | 0.29 ± 0.03 | 0.35 ± 0.13 | 0.04 ± 0.02 |

The 0.3.1 and no-plugin columns used emulated sessions; the 0.12.1 arm, real headless ones: the method differs.
In 0.14.0, a Sonnet design with a Haiku build scored 39.3 of 40 stores (tiers S, M, L), against 38.0 for Haiku alone ([changelog](../CHANGELOG.md), no run count). [bus-transfer](../examples/bus-transfer) has no recorded legs here.

### Use cases

| Project | Task |
| --- | --- |
| [supermarket-route](../examples/supermarket-route) | the best route through a supermarket |
| [bus-transfer](../examples/bus-transfer) | an earliest-arrival bus transfer planner |

## Benchmark notes

The latest benchmarked release is Herd 0.19.0, compared against 0.18.1 ([SUITE.md](../examples/SUITE.md)): no significant difference in correct runs. The rest of this section is about earlier rounds. In the 0.18.0 round (Sonnet designs, Haiku 5.5 builds), on supermarket-route, with strict scoring on 48 stores and the 6-case robustness probe, over 3 runs: 48.0 ± 0.0 valid stores, 3 of 3 runs fully correct, 6.0 ± 0.0 bad inputs handled, $0.51 ± 0.05 per run, 9.3 ± 0.3 active minutes; leak audits clean. See the [Benchmark table](#benchmark).

The task is a route optimizer for picking a shopping list in a supermarket, run with Claude Sonnet 5.5 and Claude Haiku 5.5, 6 runs each. The 0.3.1 round, including both no plugin columns, used emulated sessions; the 0.12.1 arm used real headless sessions, so the two differ in method.

In 0.14.0 (see [changelog](../CHANGELOG.md)), end to end, a Sonnet design with a Haiku build scored 39.3 of 40 stores on tiers S, M, L, against 38.0 for Haiku alone; the changelog does not state the run count for this.

Full results and limits: [BENCHMARK.md](../examples/supermarket-route/BENCHMARK.md). The [bus-transfer](../examples/bus-transfer) task and its hidden verifier exist, but there are no recorded legs in the repository yet. The [refactor-bench](../examples/refactor-bench) task (six RefactorBench flask refactors, scored by AST test and flask suite) exists too, with no recorded legs yet.

## Supervising an unattended run

```
herd supervise [--task SLUG] [--json] [--grace S] [--attempts N] [--max-minutes M]
               [--max-cost USD | --max-tokens T] [--acceptance DIR --acceptance-cmd CMD] [--prompt TEXT]
               -- <agent command...>
```

runs a coding agent from a terminal and decides afterwards, from Herd's own state, whether its task is done (issues
#382, #384, #385, #386). It does not pick a model: the command after `--` is the launcher, for example
`claude -p {prompt} --output-format json` or `codex exec --json {prompt}`. `{prompt}`, as its own argument or inside
one, takes `--prompt TEXT` on the first attempt and the resume brief on later ones.

1. Before the launch it notes every task here and in this checkout's worktrees.
2. The agent runs in its own process group, with stdin closed and its output shown as usual. SIGINT or SIGTERM to
   the supervisor sends SIGTERM to the whole group, waits `--grace` seconds (10 by default), then sends SIGKILL.
3. After the agent exits, the task is the one that was started or changed (`--task` names it instead). None, or more
   than one, is `incomplete` with the reason.
4. The verdict: `cancelled` if the supervisor was stopped or the task was cancelled (`herd cancel`); `complete` if
   `done_problems()`, the rule set `herd done` refuses with, finds nothing and the acceptance tests (below) pass;
   otherwise `incomplete`, with the problems.

The verdict never comes from `evidence.md`, a missing `.herd/active`, the agent's final message or its exit code. An
agent that passes `herd done` and then edits code is `incomplete`: the evidence is stale. An agent that exits
non-zero with valid evidence is `complete`, and the exit code is shown. Exit codes: 0 complete, 1 incomplete,
2 usage error or the command could not start, 3 cancelled (SIGINT or SIGTERM, also while the task is checked or
the acceptance tests run), 4 stopped by a limit. `--json` prints the report as one object on stdout; the agent's own
output then goes to stderr. When the agent exits, anything it left running in its process group is stopped before
the verdict is read. On Windows only the agent itself is stopped, not its children.

**Limits (issue #385).** `--attempts N` (default 1) starts the agent again after an `incomplete` verdict, up to N
times; it needs `{prompt}` in the command. It stops early with `no-progress` when an attempt ends with the same
problems as the one before. `--max-minutes M` is one deadline over all attempts: at the deadline the agent's group
gets SIGTERM, then SIGKILL after the grace. `--max-cost USD` reads the agent's own cost from its structured output
only: Claude Code's `--output-format json` or `stream-json` (`total_cost_usd`). `--max-tokens T` reads `codex exec
--json` (`turn.completed` usage: input plus output tokens; cached input and reasoning tokens are already inside them) and stops the agent mid-run. With
no such output the cost is `unknown` and the report says the limit was not enforced; time and attempts still apply.
A run over a limit is never `complete`, even when the evidence passes, and exits 4. `supervise.json` in the task
folder records each attempt: start, end, exit code or signal, seconds, cost or tokens, problems, acceptance result
and stop reason (`complete`, `cancelled`, `attempts`, `no-progress`, `time-limit`, `cost-limit`, `token-limit`).

**Resuming (issue #384).** `herd resume-brief [slug]` is read-only. It refuses, with one line and exit 1, a task that
was cancelled, is done (`herd reopen` changes one), has lost or unreadable state, whose checkout is on another
branch, or whose start commit is gone. Otherwise it prints a continuation prompt: goal, route, the step reached,
each criterion as fresh, stale or failing, the open problems and the next command. Attempt 2 onward gets it as its
prompt and runs in the task's checkout. The run skill uses it when `herd status` shows a task an earlier session
left unfinished.

**Hidden acceptance tests (issue #386).** `--acceptance DIR --acceptance-cmd CMD` holds tests the builder never
sees: DIR must be outside the repository. After an attempt whose `done_problems()` is empty, the working tree
(without `.git` and `.herd`) is copied to a temporary folder, DIR's files are written over it, CMD runs there and the
copy is deleted; the checkout is never changed. `acceptance.json` in the task folder records a hash of DIR, the
command, the exit code and the failing test names (unittest `FAIL:` and `ERROR:` lines, pytest `FAILED` lines). A
failure is `incomplete` and names the failing tests, never their source; the next attempt's brief lists those names
and says to run `herd reopen` first. The tests must call only interfaces the request names: supervise cannot fix a
vague request. An exit code alone cannot show which tests ran (a `discover` pattern can miss `hidden.py`, issue
#415): `--acceptance-ids FILE` (outside the repository, one test id per line, unittest `mod.Class.test` or pytest
`mod.py::Class::test`) makes CMD write a per-test report, JUnit XML or a JSON map of id to `passed`, `failed` or
`skipped`, to the path in `$HERD_ACCEPTANCE_REPORT` (pytest: `--junitxml="$HERD_ACCEPTANCE_REPORT"`). Acceptance passes
only when every listed id passed in it. Without the file the report says which tests ran is not checked. A passing
run whose output says it ran zero tests never passes.

A check or attack must leave the work as it found it: a file it changes while `herd verify` runs makes `herd done`
refuse (issue #413). New files it writes (scratch output) and interpreter caches are fine. A gitignored file that a
check names is hashed into the evidence, so editing it after verify makes the evidence stale (issue #412).

The regression check at `herd done` blocks a test that newly fails as well as a lost pass: one the init baseline
never saw (collected only now, such as a conditionally registered test or a new parameter) or saw skipped (issue
#416). Tests that already failed at init stay allowed.

`herd init` takes no baseline for a suite Herd can select single tests from (the unittest adapter, plain `pytest`): `herd done` runs the suite once, then reruns on the start commit, in a temporary worktree, only the tests that do not pass now (failed, skipped or gone), and refuses a start-commit pass that no longer passes ([regression.md](regression.md)). For any other suite, `herd init` waits at most 60 s for the baseline; a slower one is taken at `herd done`, in a temporary worktree of the start commit plus the tracked changes present at init (`git stash create`). Nothing runs in the background (0.24.6 started a detached process, which could not write its result under Claude Code's macOS sandbox).

After the first verify the guard denies an edit tool that changes the check of a human criterion in `task.toml`, and says which check to keep: `herd done` would refuse it (`human-check-changed`), and only the human can settle that. A `herd note --human-change` for that id lets the edit through, and narrowing a shared human check stays allowed. A shell write to `task.toml` is not read by the guard; `herd done` still refuses it and names the frozen check.

**Early stops (issue #383).** The full plugins have a Stop hook, `herd stop-record`, that never blocks (the blocking
gate was removed in issue #297). When a turn ends while a task is active, it appends one line to the task's
`stops.jsonl`: host, session, whether `herd done` was tried and refused, the evidence state and the open problems
from the stored evidence. With no active task it writes nothing. The evals count early stops from it before any
blocking is decided. The hook-free editions have no Stop hook; `herd supervise` is their fallback.

`supervise.json`, `acceptance.json`, `stops.jsonl`, `done-refused` and `pr-ci-draft` are Herd's state: the guard denies an agent's
edits to them.

How supervise, the agent, its hooks, the CLI and the state connect: [architecture](architecture.md).

## Independent criteria review

After design and before implementation, the full Claude run skill asks a separate read-only reviewer to test the
criteria against a plausible partial solution. The builder adds checks for supported gaps without editing frozen
checks. Codex and hook-free sessions report self-review. This is a workflow instruction. The CLI does not attest
to the review or require a review to mark a task done. Evaluation records count successful reviewer tool calls.
