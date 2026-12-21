<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo.svg" alt="Herd" width="300">
  </picture>
</p>

<h3 align="center">Hand an agent a goal. Get back code and proof.</h3>

<p align="center"><strong>Shift left, with autopilot.</strong></p>

<p align="center">You write the goal and your success criteria. Herd runs the rest on autopilot and returns code plus evidence, as a pull request if you ask.<br>Herd 0.18.0 (Sonnet designs, Haiku builds): fully correct in 3/3 runs at $0.51 per run. Bare Sonnet, same prompt, no plugin: 2/6 at $0.52. Bare Opus: 0/3 at $2.51. <a href="#benchmark">Benchmark</a></p>

<p align="center">
  <a href="https://github.com/Beovulfo/herd-sdlc/actions/workflows/ci.yml"><img alt="tests" src="https://github.com/Beovulfo/herd-sdlc/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="license: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue.svg"></a>
  <img alt="python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue.svg">
  <img alt="Claude Code plugin" src="https://img.shields.io/badge/Claude%20Code-plugin-2e7d32.svg">
  <img alt="stars" src="https://img.shields.io/github/stars/Beovulfo/herd-sdlc">
</p>

<p align="center">
  <img src="assets/demo.gif" alt="A real /herd:run session in Claude Code">
  <br><sub>Session recorded on Herd 0.14.1, sped up.</sub></p>

Herd is a plugin for [Claude Code](https://claude.com/claude-code) and [Codex](docs/codex.md). It is done only when **runnable checks prove the criteria pass** (`herd done`), and returns code plus **evidence**: output, commit SHA, timestamps.
A small Python CLI, standard library only. Run agents unattended with [`herd supervise`](#architecture); an [eval suite](#evals) scores every Herd version.

## Quickstart

```text
/plugin marketplace add Beovulfo/herd-sdlc
/plugin install herd@herd-sdlc
```

That is the default: the full plugin, with hooks. On Codex, run `codex plugin marketplace add Beovulfo/herd-sdlc`, then `codex plugin add herd@herd-sdlc`, and trust its hooks via `/hooks` ([Codex](docs/codex.md)).
[Hook-free editions](docs/hook-free.md) exist, without the guard hooks.

You need Claude Code or Codex, Python 3.11 or newer as `python3`, and a git repository; `herd pr` also needs `gh`. In Claude Code: `/herd:run Add a --json flag to the export command. Output must be valid JSON with every row.` More: [Quickstart](https://github.com/Beovulfo/herd-sdlc/wiki/Quickstart).

Add "and open a PR" to the request and Herd opens a pull request whose description is the evidence (needs `gh` and a GitHub remote); `herd pr` keeps it a draft until CI is green. `[pr] open = true` in `herd.toml` makes it the default.

## How it works

```mermaid
flowchart LR
    G[Goal] --> C[Criteria<br/>each with a check]
    C --> K[Plan 6 attacks]
    K --> R[Red<br/>checks fail first]
    R --> B[Build<br/>tests first]
    B --> X[Attack<br/>try to break it]
    X --> V{herd verify}
    V -->|failing| B
    V -->|passing| E[Evidence<br/>herd done]
```

A check is a shell command: exit 0 means pass. Your criteria are quoted verbatim and never weakened. Docs-only changes skip design and attacks ([docs route](docs/how-it-works.md#the-docs-route)).
Hand-solved cases (`--cases`, changed with `--owned-changed`) check whole output.
See [workflow](docs/how-it-works.md), [environment](docs/environment.md).

## Architecture

```mermaid
flowchart TB
    subgraph HUMAN["1. Human"]
        direction LR
        H1["Goal and success criteria,<br/>each with a check"]
        H2["Hidden acceptance tests,<br/>in a folder outside the repo"]
        H3["Reviews the evidence<br/>and the pull request, merges"]
    end

    subgraph SUP["2. herd supervise: outside the agent's session"]
        direction LR
        S1["Launch attempt N<br/>own process group"]
        S2["Limits<br/>--max-minutes, --max-cost,<br/>--max-tokens: SIGTERM, SIGKILL"]
        S3["Verdict<br/>done_problems() + acceptance run<br/>in a temp copy of the tree"]
        S4["Retry<br/>--attempts N, no-progress stop,<br/>prompt = resume brief"]
        S1 --> S2 --> S3 -->|incomplete| S4 -->|next attempt| S1
    end

    subgraph AGENT["3. Coding agent: Claude Code or Codex, with the Herd plugin"]
        direction LR
        A1["Run skill<br/>criteria, red, build,<br/>attacks, herd done"]
        A2["Claude Code only:<br/>herd-designer, herd-builder<br/>subagents on the [models]"]
        A3["Hooks<br/>preinit, guard, lint, Stop record<br/>+ design hook on Claude Code"]
        A1 --> A2
    end

    subgraph HERD["4. herd CLI and its state"]
        direction LR
        C1["herd init, check, verify, done,<br/>status, reopen, cancel, pr,<br/>resume-brief"]
        T1[".herd/tasks/SLUG<br/>task.toml, evidence.json, red.json,<br/>frozen.json, notes.jsonl, supervise.json,<br/>acceptance.json, stops.jsonl"]
        C1 -->|writes| T1
    end

    subgraph REPO["5. Repository and GitHub"]
        direction LR
        R1["Working tree<br/>branch herd/SLUG"]
        R2["gh: pull request<br/>with the evidence, CI"]
        R1 -->|herd pr| R2
    end

    H1 -->|"/herd:run or --prompt"| S1
    H2 -->|"--acceptance DIR"| S3
    S1 -->|"claude -p / codex exec"| A1
    A1 -->|runs| C1
    A1 -->|edits code| R1
    C1 -->|runs the checks in| R1
    A3 -.->|"guard: denies edits to"| T1
    A3 -->|"Stop: appends a line to stops.jsonl"| T1
    S3 -->|reads, records supervise.json| T1
    S4 -->|herd resume-brief| C1
    S3 -->|"verdict, exit code, cost"| H3
    R2 -->|"evidence, CI"| H3
```

`herd supervise` runs Claude Code or Codex outside the agent's session and decides done from Herd's state and hidden
acceptance tests, within attempt, time and cost limits; a retry starts from `herd resume-brief`.
Each part, and the Stop hook that only records early stops: [docs/architecture.md](docs/architecture.md).

## Evals

Herd holds itself to its own rule: a version is better only when runnable checks say so.

[One eval suite](https://github.com/Beovulfo/herd-sdlc/wiki/Evals) of [94 cases](https://github.com/Beovulfo/herd-sdlc/wiki/Eval-cases) scores each change: real bugs mined from Herd's own history, adversarial rewrites of them, SWE-bench Verified, UI builds and one-step behaviour evals.
Each block reports the same metrics: resolve rate, **false done** (`herd done` passed, the hidden tests fail), regressions, test tampering, cost and minutes per run.

Bug track, Haiku, one run per case ([0.21.3](evals/results/0.21.3/README.md), [0.21.4](evals/results/0.21.4/README.md), [0.23.0](evals/results/0.23.0/README.md), [0.23.1](evals/results/0.23.1/README.md)):

| Herd | Block, cases | Resolved | Target tests passing | False done | Skipped `herd init` | $ per run |
| --- | --- | --- | --- | --- | --- | --- |
| 0.21.3 | history, 27 | 3 (11%) | 47% | 75% | 7 | 0.245 |
| 0.21.4 | history, 27 | 4 (15%) | 40% | 86% | 1 | 0.334 |
| 0.21.4 | adversarial, 8 | 5 (62%) | 58% | 20% | 0 | 0.293 |
| 0.23.0 | history, 27 | 5 (19%) | 44% | 80% | 1 | 0.370 |
| 0.23.0 | adversarial, 8 | 5 (62%) | 75% | 43% | 0 | 0.476 |
| 0.23.1 | history, 27 | 6 (22%) | 44% | 82% | 1 | 0.383 |
| 0.23.1 | adversarial, 8 | 5 (62%) | 58% | 40% | 0 | 0.294 |

Each failure found became a rule, measured by the next run:

| Found by the bug track | What Herd does now |
| --- | --- |
| 7 of 27 runs never ran `herd init` | The guard denies edits until it runs (0.21.4): 1 of 27 next run |
| Sonnet skipped `herd init`, editing through Bash | The guard denies shell writes too (0.23.1, `$VAR` fix 0.23.2) |
| False done on narrow criteria | `herd done` refuses shared human checks (0.21.5), and a request sentence with no human criterion (0.21.7) |
| A run kept editing after `herd done`, breaking the tree | The guard denies edits after done (0.21.6); `herd supervise` judges done from outside, with hidden acceptance tests (0.22.0, 0.23.0) |

False done is the open problem. One run per case gives wide error bars: what counts is the direction between versions.
Before a merge, continuous evaluation runs a tier of the bug track (needs `claude` signed in):

```text
python3 evals/ce.py run --tier smoke --herd-tag HEAD   # 8 cases, about 2.5 USD: each plugin change
python3 evals/ce.py run --tier full --herd-tag HEAD    # all 37 cases, about 12 USD: each new version
```

The gate fails on a resolve-rate drop against the newest stored results, a rise in false done or regressions, or any test tampering. On the smoke tier, minutes per run fell from about 18 (0.23.5) to 9 (0.24.11) and unfinished runs to 0; the gate passed on 0.24.10 and 0.24.11.
The strategy (which check runs when, who pays, and how a failure is triaged as Herd's or the eval's), design and thresholds: [docs/evals.md](docs/evals.md).

## Benchmark

Herd 0.19.0 against 0.18.1 on Claude Code 2.1.335 ([SUITE.md](examples/SUITE.md)): correct runs 5 of 6 against 5 of 6 on supermarket-route, 6 of 6 against 6 of 6 on bus-transfer, 29 of 33 against 30 of 33 on 11 small tasks, 17 of 21 against 18 of 21 on 7 hard tasks. No significant difference.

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

Per-run data: [Benchmark wiki](https://github.com/Beovulfo/herd-sdlc/wiki/Benchmark). Method: [BENCHMARK.md](examples/supermarket-route/BENCHMARK.md).

### Earlier: with and without Herd

A supermarket route optimizer, 6 runs per arm, mean ± sd.

| Measure | Sonnet + Herd 0.3.1 | Sonnet, no plugin | Haiku + Herd 0.12.1 (real hooks) | Haiku, no plugin |
| --- | --- | --- | --- | --- |
| Valid stores, of 48 | 48.0 ± 0.0 | 45.2 ± 4.8 | 47.3 ± 1.6 | 41.7 ± 2.7 |
| Bad inputs handled, of 6 | 6.0 ± 0.0 | 3.5 ± 0.5 | 6.0 ± 0.0 | 4.3 ± 2.0 |
| Cost per run (USD) | 0.61 ± 0.09 | 0.29 ± 0.03 | 0.35 ± 0.13 | 0.04 ± 0.02 |

The 0.3.1 and no-plugin columns used emulated sessions; the 0.12.1 arm, real headless ones: the method differs.
In 0.14.0, a Sonnet design with a Haiku build scored 39.3 of 40 stores (tiers S, M, L), against 38.0 for Haiku alone ([changelog](CHANGELOG.md), no run count). [bus-transfer](examples/bus-transfer) has no recorded legs here.

## Settings

In `herd.toml`: [settings](https://github.com/Beovulfo/herd-sdlc/wiki/Settings).

| Table | Default |
| --- | --- |
| `[floor]` | `high`: `migrations/**`, `auth/**`, `billing/**`, `herd.toml`; `medium`: `api/**`; any other path is medium |
| `[models]` | Full plugin on Claude Code: `design = "sonnet"`, `build = "haiku"`; fix route: haiku for both. Hook-free Claude: sonnet for both. Codex: its session |
| `[worktree] required = true` | off |
| `[pr] open = true` | off; `herd verify` refreshes description; `--draft`, `--milestone NAME` |
| `[test] command` | `uv run pytest` with `uv.lock`, else `pytest`; [regressions](docs/regression.md) |
| `herd init --branch <name>` | branch `herd/<slug>` |

## Use cases

| Project | Task |
| --- | --- |
| [supermarket-route](examples/supermarket-route) | the best route through a supermarket |
| [bus-transfer](examples/bus-transfer) | an earliest-arrival bus transfer planner |

## Learn more

- Wiki: [How Herd works](https://github.com/Beovulfo/herd-sdlc/wiki/How-Herd-works), [Example](https://github.com/Beovulfo/herd-sdlc/wiki/Example), [Attacks](https://github.com/Beovulfo/herd-sdlc/wiki/Attacks), [Hooks and guard](https://github.com/Beovulfo/herd-sdlc/wiki/Hooks-and-guard), [Commands](https://github.com/Beovulfo/herd-sdlc/wiki/Commands), [Benchmark](https://github.com/Beovulfo/herd-sdlc/wiki/Benchmark), [Design and roadmap](https://github.com/Beovulfo/herd-sdlc/wiki/Design-and-roadmap)
- [Running unattended](docs/how-it-works.md#supervising-an-unattended-run), [architecture](docs/architecture.md), [evals](docs/evals.md), [design eval](examples/design-eval/README.md), [requirements](docs/PRD.md), [changelog](CHANGELOG.md)

## Contributing

Questions: [GitHub Discussions](https://github.com/Beovulfo/herd-sdlc/discussions). Setup, checks and rules: [CONTRIBUTING.md](CONTRIBUTING.md).
New here? Try a [good first issue](https://github.com/Beovulfo/herd-sdlc/labels/good%20first%20issue).

## Status

Version 0.24.12 ([changelog](CHANGELOG.md)). CI tests Python 3.11–3.13.
Not yet done: a three-run eval baseline, many live runs across project types, and issue-to-pull-request automation on GitHub.
Checks run as shell commands with your permissions: read a task file as you read code.

[![Star History](https://api.star-history.com/svg?repos=Beovulfo/herd-sdlc&type=Date)](https://star-history.com/#Beovulfo/herd-sdlc)

## License

[Apache License 2.0](LICENSE)
