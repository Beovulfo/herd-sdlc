# How Herd works

The detail behind the [README](../README.md): the problem, each step of a run, models, settings and benchmark notes.

## The problem

Most agent workflows ask people to write long requirement lists, then trust the agent when it says "done". Herd flips that: you give a goal and, if you like, success criteria; the agent returns the code and **evidence** (command output, commit SHA, timestamps). You review evidence, not process.

- **Done means proven.** A Stop hook blocks the agent from finishing until every check passes, with evidence newer than the last edit. It blocks the session that ran `herd init` and the last session to run a herd command in that checkout, such as one that continues the task. Any other, such as a parent that spawned the session into the same worktree and ran no herd command, stops freely. A session started with `/herd:run` that edits files but never runs `herd init` is blocked too and told to start a task, at most three times.
- **Your words stay yours.** Criteria you write are quoted verbatim and never weakened.
- **Caveats surface early.** The agent must try to break its own work and log what it finds.
- **Light.** A small Python CLI on the standard library, no dependencies, plain-text task files.

Herd only asks you something when an action is irreversible or a real trade-off needs a human.

## Quickstart notes

CI tests Python 3.13, and also 3.11 and 3.12 when code changes. For a trivial change, say "quick fix". To plan how to prove a change for your project type, run `/herd:evidence`.

## The run

```mermaid
flowchart LR
    A[Goal] --> B[Intake and risk floor<br/>branch herd/slug<br/>opt-in: own worktree]
    B -->|standard| C[Criteria with checks]
    B -->|trivial: quick route| Q[One criterion, one check]
    C --> K[Plan 6 attacks<br/>each with a check]
    K --> R[Red first<br/>checks fail before the work]
    Q --> R
    R --> D[Build: plan, tests first, code]
    D -->|standard| X[Break it<br/>generated cases, scale<br/>6 attacks, each with a check]
    D -->|quick route| F
    X --> F[herd verify<br/>criteria and attack commands]
    F -->|failing| D
    F -->|passing| G[herd done<br/>evidence report]
    S[Stop hook] -.->|blocks finishing until the conditions hold| G
    G -->|on by default| P[herd pr<br/>PR with the evidence]
```

`herd init` records your request itself: the text of your latest `/herd:run` message in the session log. `--request` counts only when there is none; a differing one is kept as a decision note.

The designer lists every limit it puts on a valid input in top-level `narrowings` in task.toml (`narrowings = []` if none). `herd check` fails on a missing list, a bad entry or a `quote` that is not a literal substring of the request, and `evidence.md` and the PR description list every narrowing under "Limits the design adds", each with its quote when it has one, marked as in your request or not (0.17.0). The quote check does not prove the quote allows the limit, so the human judges each one.

Every criterion has a `check`, a shell command where exit 0 means pass. Before any code, the agent also logs six standard attacks, so they shape the design. On the standard route the first `herd verify` refuses while one has no note. For `recount`, `refusal` and `other-reading`, `--covered-by <criterion id>` reuses a criterion's check instead of a second test.

The agent also writes its hand-solved cases before any code: `owned/cases` holds `<name>.in` and `<name>.out` pairs (issue #190). `herd note --tried --attack other-reading --example "prog {in}" --cases <folder>` runs the program on each input and compares its whole stdout with the `.out` file, line by line; the first failing case is the fault. `evidence.md` and the PR description show every case's input and expected output right after the limits, each cut to 40 lines with the count left out (`## Hand-solved cases`). Before red, a second look at those cases (0.18.0): the main session spawns `herd:herd-checker` on the design model, in the foreground, after the designer's attacks. It runs `herd case-brief` (the request, the criteria and each case in full) and records one `herd note --case-check`: `consistent`, or `contradiction` with `--case` names. Herd refuses the first verify until that note exists for the owned files as they are. The first verdict is final: a contradiction does not send the design back or need a second checker run; each contradiction's open points show under "Limits the design adds". Herd decides only from the verdict and case names, never from the note's text.

The folder and the other-reading note are frozen at the first `herd verify`: a change fails the attack, and `herd note --owned-changed "<reason>"` re-freezes it at the next full verify, shown first in the report. The program must not name the owned folder or a case file, and at high risk the human's own message must state the reason. At low risk, `--expect` (one expected text) still works in place of `--cases`. The checks run once before any work and should fail: `herd verify --red` exits 0 when every check fails, and 1 when one already passes, ran zero tests, or no criterion has a check. `herd verify` runs no check when the work, `task.toml` and the attack notes are unchanged since the last full run; `--fresh` runs them all.

Each verify records how long every criterion and attack check took (`seconds` in `evidence.json`). The report shows each criterion's time as `(N s)`, and `herd verify` prints the total and names any check over 60 s. The time is evidence only: it never fails a criterion.

A limit logged with `herd note --open` gets a number. Once it is resolved, `herd note --fixed --closes N "text"` closes it: it leaves "Not proven" in the final report and the PR, and shows under "Caveats" as closed.

Untrusted input is refused, not tolerated: contradictory entries, or a broken entry that could change a requested answer, end in an error, not a warning with exit 0. The agent then builds, tries to break the result and verifies. No second model reviews the change: bugs outside the attacks and criteria are not caught.

The run skill and the agent descriptions ask for `run_in_background: false`, which runs the designer, builder and checker subagents in the foreground where the Agent tool offers the parameter. The guard denies `herd:herd-designer`, `herd:herd-builder` or `herd:herd-checker` with `run_in_background: true`, with or without a task. It allows an omitted value, except in headless sessions (`CLAUDE_CODE_ENTRYPOINT=sdk-cli`), which offer the parameter and must send it. Interactive sessions by default offer no such parameter and run the spawn in the background, even when the model sends `false` (spike S7, [`docs/spikes/s7-interactive-spawn.md`](spikes/s7-interactive-spawn.md)). A background subagent is listed as `running` in the Stop input's `background_tasks`, so the Stop gate allows the stop, writes nothing and waits for the completion notification. When the parameter is not offered, the run skill says to spawn, end the turn and wait. An orchestrating agent (a subagent that is handed a Herd task) sends the same call: its hook input carries `run_in_background: false` too, plus `agent_id` and `agent_type` (spike S6, [`docs/spikes/s6-subagent-agent-call.md`](spikes/s6-subagent-agent-call.md)), and the guard allows it. A denial names the value it received. A denied call that is retried in the foreground is reported as `recovered`. A nested `/herd:run` that ends in a `herd done` refusal for a missing design is not proven to work; the route proven to work is to start a headless `claude -p "/herd:run ..."` session in the project and take its result.

`herd done` writes the evidence report. `herd pr` is on by default, and that report is the pull request description; Herd never merges. With no GitHub remote (`origin` not on github.com or ssh.github.com) or no `gh` on PATH, `herd pr` prints one line (`no pull request: ...`), exits 0 and pushes nothing; `herd done` names the same reason in its `Proven:` line and in `evidence.md`. `[pr] open = false` turns the PR off (`--yes` overrides it once). `herd done` asks for a commit only where a PR is on and can open. A broken `herd.toml` or a non-boolean `open` refuses `herd pr` without `--yes`, since a push cannot be undone. Once the PR exists, every `herd verify` rewrites that description from the latest evidence (body only; a failed `gh` call is one warning line). Lines after Herd's footer line, such as `Closes #N`, are kept, also by `herd pr` and `herd done`. `herd pr --draft` opens a draft and `--milestone NAME` sets the milestone, on a new or an open PR; a flag left out changes nothing, and any other flag is refused before anything is pushed. During a task the guard denies `git push` and names `herd pr` instead.

## Models

On the standard route Herd designs on one model and builds on another. The defaults are Sonnet for design and Haiku for the build. Change them in `herd.toml` at the project root:

```toml
[models]
design = "sonnet"   # criteria, the "be specific" second look, the six attacks, the case checker
build = "haiku"     # the code
```

Each takes a tier (`haiku`, `sonnet`, `opus`) or a model name, and matches any model id that contains it. The values are read at `herd init`. `herd status` prints both and says what runs in your session and what in a subagent. When your session's model is the `design` model, it designs itself. `herd done` refuses a design that was not made on the `design` model.

## Settings

All optional, in `herd.toml` at the project root. Without it, Herd uses these defaults.

| Table | Default | What it does |
| --- | --- | --- |
| `[floor]` | `high`: `migrations/**`, `auth/**`, `billing/**`, `herd.toml`; `medium`: `api/**`; any other path is medium | Risk floor by path; a high floor means one approval question and no quick route |
| `[models]` | `design = "sonnet"`, `build = "haiku"` | Which model designs and which builds ([Models](#models)) |
| `[worktree] required = true` | off | Every task starts in its own git worktree |
| `[pr] open = false` | on | Herd pushes the task branch and opens its pull request; `[pr] open = true` also allows a non-GitHub origin, such as GitHub Enterprise or an SSH alias |

All settings: [Settings](https://github.com/Beovulfo/herd-sdlc/wiki/Settings).

## Mutation testing

A green suite shows the tests pass, not that they would fail on a bug. Mutation testing changes the code (flips a comparison, drops a branch, swaps a string) and reports each change no test catches. It is local and opt-in, not in CI: a run takes minutes per group.

```sh
python3 tests/mutate.py gate                  # or guard, done, verify, triage
python3 tests/mutate.py gate DIR NAME ...     # only these mutants, in DIR (names as printed)
```

It runs [mutmut](https://github.com/boxed/mutmut) 3.9.0 through `uvx` (`uvx --with pytest mutmut==3.9.0`), so nothing is added to the project. The script copies the repository to a temporary folder, limits mutation to the group's functions and test modules, runs `mutmut run`, and prints a summary and one line per surviving mutant with its line in the source tree. The source tree is never changed.

| Group | Functions mutated | Test modules |
| --- | --- | --- |
| `gate` | `herd.py`: `gate`, `_gate_no_task`, `_other_session`, `_owned_by`, `_count`, `_skipped_init` | `test_herd_cli`, `test_harness_rules`, `test_herd_quality`, `test_gate_mutants` |
| `guard` | `herd.py`: `guard`, `_deny`, `guard_root`, `guard_config`, `_shell_text`, `_segments`, `_target_hit`, `_has`, `_rule_hit`, `_written`, `_protected` | `test_herd_guard`, `test_guard_agent`, `test_designer`, `test_guard_mutants` |
| `done` | `herd.py`: `problems`, `attack_problems`, `missing_programs` (what `herd done` refuses on) | `test_herd_cli`, `test_attack_commands`, `test_example_expect`, `test_content_fresh`, `test_other_reading`, `test_harness_rules`, `test_herd_quality`, `test_done_mutants` |
| `verify` | `herd.py`: `verify`, `verify_only`, `_verify_inputs`, `unchanged_evidence` | `test_herd_cli`, `test_verify_cache`, `test_attack_commands` |
| `triage` | all of `herd_triage.py` | `test_herd_triage` |

Why a script and not only mutmut's own settings: mutmut has no setting that limits it to some functions, and mutating all of `herd.py` makes a 45 MB module that takes minutes to compile in every test process. The script wraps every other top-level block of `herd.py` in `# pragma: no mutate start` / `end` in the copy only. mutmut also names a module by its path, so the copy moves `plugin/` to the top (the tests import `scripts.herd`).

`test_herd_guard`'s `test_guard_is_fast` is left out: mutmut's own overhead breaks its time limit.

Measured on 2026-11-28 (10-core Mac): triage 50 s, gate 7 min, guard 11 min, done 29 min; verify (1174 mutants) did not finish in 90 min, so its results are a sample.

Limits: mutmut runs, for each mutant, only the tests that called the mutated function in its own process. A test that reaches the function only through a `herd.py` subprocess still sees the mutant but is not picked for it, so a mutant counted "no tests" may be caught by a subprocess test.

## Benchmark notes

The task is a route optimizer for picking a shopping list in a supermarket, run with Claude Sonnet 5.5 and Claude Haiku 5.5, 6 runs each. The 0.3.1 round, including both no plugin columns, used emulated sessions; the 0.12.1 arm used real headless sessions, so the two differ in method.

In 0.14.0 (see [changelog](../CHANGELOG.md)), end to end, a Sonnet design with a Haiku build scored 39.3 of 40 stores on tiers S, M, L, against 38.0 for Haiku alone; the changelog does not state the run count for this.

Full results and limits: [BENCHMARK.md](../examples/supermarket-route/BENCHMARK.md). The [bus-transfer](../examples/bus-transfer) task and its hidden verifier exist, but there are no recorded legs in the repository yet.
