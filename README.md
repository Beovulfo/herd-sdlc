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
  <br><sub>Session recorded on Herd 0.14.1, sped up. Red output is expected, including a self-corrected error. No pull request: the demo repo has no GitHub remote.</sub></p>

Herd is a [Claude Code](https://claude.com/claude-code) plugin. You give a goal; the agent plans, builds, tries to break its work and verifies.
It stops only when **runnable checks prove the criteria pass**, and returns code plus **evidence**: output, commit SHA, timestamps.
You review evidence, not process. A small Python CLI, standard library only.

## Quickstart

```text
/plugin marketplace add Beovulfo/herd-sdlc
/plugin install herd@herd-sdlc
```

You need Claude Code, Python 3.11 or newer as `python3`, and a git repository; `herd pr` also needs `gh`.
Then, in your project: `/herd:run Add a --json flag to the export command. Output must be valid JSON with every row.`
Trivial change? Say "quick fix". More: [Quickstart](https://github.com/Beovulfo/herd-sdlc/wiki/Quickstart).
A bug fix or a refactor of existing code takes the fix route when `herd triage` suggests it: Haiku for every step, a limit of 5 code files and 150 added lines. See [How it works](docs/how-it-works.md#the-fix-route).

Add "and open a PR" to the request and Herd opens a pull request whose description is the evidence (needs `gh` and a GitHub remote); `[pr] open = true` in `herd.toml` makes it the default.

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
    S[Stop gate] -.->|blocks finishing until checks pass| E
```

A check is a shell command: exit 0 means pass. Your criteria are quoted verbatim and never weakened.
Hand-solved cases (`--cases`, changed with `--owned-changed`) check whole output.
Every step in detail: [docs/how-it-works.md](docs/how-it-works.md).

## Settings

Optional, in `herd.toml` at project root. All of them: [Settings](https://github.com/Beovulfo/herd-sdlc/wiki/Settings).

| Table | Default |
| --- | --- |
| `[floor]` | `high`: `migrations/**`, `auth/**`, `billing/**`, `herd.toml`; `medium`: `api/**`; any other path is medium |
| `[models]` | `design = "sonnet"`, `build = "haiku"` |
| `[worktree] required = true` | off |
| `[pr] open = true` | off; `herd verify` refreshes description; `--draft`, `--milestone NAME` |
| `herd init --branch <name>` | branch `herd/<slug>` |

## Benchmark

Herd 0.18.0 (Sonnet designs, Haiku builds) was fully correct in 3 of 3 runs at $0.51 per run; bare Sonnet, same prompt, no plugin, in 2 of 6 at $0.52; bare Opus in 0 of 3 at $2.51.

| Measure (strict scoring) | $\color{green}{\text{Herd 0.18.0 (Sonnet design + Haiku build, 3 runs)}}$ | Sonnet + Herd 0.14.14 (3) | Sonnet, no plugin (6) | Haiku, no plugin (3) | Opus, no plugin (3) |
| --- | --- | --- | --- | --- | --- |
| Valid stores, of 48 | $\color{green}{\text{48.0 ± 0.0}}$ | 48.0 ± 0.0 | 23.8 ± 26.1 | 21.7 ± 16.6 | 7.7 ± 6.6 |
| Runs with every store valid | $\color{green}{\text{3 of 3}}$ | 3 of 3 | 2 of 6 | 0 of 3 | 0 of 3 |
| Bad inputs handled, of 6 | $\color{green}{\text{6.0 ± 0.0}}$ | 6.0 ± 0.0 | 4.3 ± 0.8 | 5.0 ± 1.0 | 4.0 ± 1.0 |
| Cost per run | $\color{green}{\text{\\$0.51 ± 0.05}}$ | $1.17 ± 0.24 | $0.52 ± 0.04 | $0.13 ± 0.07 | $2.51 ± 0.26 |
| Active minutes per run | $\color{green}{\text{9.3 ± 0.3}}$ | 26.3 ± 8.3 | 9.9 ± 5.5 | 9.9 ± 4.0 | 12.6 ± 1.5 |

0.18.0 is v0.15.0 plus the 0.16.1 and 0.16.2 guard fixes. v0.15.0, 9 runs: 48.0 ± 0.0 stores, 9 of 9, 6.0 ± 0.0 bad inputs, $0.50 ± 0.10, 9.5 ± 1.0 min.

Mean ± sd. Fully correct means every store valid.
Limits: one task, 3 to 6 runs per leg; claude-*-5-5 models, Claude Code 2.1.332.

3 of the 6 bare-Sonnet runs and 1 Opus run lost every store: they added a fixed time (handover, setup or turns) the request did not ask for.
With that time set to 0, bare Sonnet scores 47.8 of 48. The other bare losses are diagonal moves and crashes on unreachable products.

Per-run data: [Benchmark wiki](https://github.com/Beovulfo/herd-sdlc/wiki/Benchmark). Method: [BENCHMARK.md](examples/supermarket-route/BENCHMARK.md).

### Earlier: with and without Herd

A supermarket route optimizer, 6 runs per arm, mean ± sd. Method and limits: [BENCHMARK.md](examples/supermarket-route/BENCHMARK.md).

| Measure | Sonnet + Herd 0.3.1 | Sonnet, no plugin | Haiku + Herd 0.12.1 (real hooks) | Haiku, no plugin |
| --- | --- | --- | --- | --- |
| Valid stores, of 48 | 48.0 ± 0.0 | 45.2 ± 4.8 | 47.3 ± 1.6 | 41.7 ± 2.7 |
| Bad inputs handled, of 6 | 6.0 ± 0.0 | 3.5 ± 0.5 | 6.0 ± 0.0 | 4.3 ± 2.0 |
| Cost per run (USD) | 0.61 ± 0.09 | 0.29 ± 0.03 | 0.35 ± 0.13 | 0.04 ± 0.02 |

The 0.3.1 and no plugin columns used emulated sessions, the 0.12.1 arm real headless ones: the method differs.
In 0.14.0, a Sonnet design with a Haiku build scored 39.3 of 40 stores (tiers S, M, L), against 38.0 for Haiku alone.
The [changelog](CHANGELOG.md) does not state the run count for this. [bus-transfer](examples/bus-transfer) has no recorded legs yet.

## Use cases

| Project | Task |
| --- | --- |
| [supermarket-route](examples/supermarket-route) | the best route through a supermarket for a shopping list |
| [bus-transfer](examples/bus-transfer) | an earliest-arrival bus transfer planner |

## Learn more

- [How it works in detail](docs/how-it-works.md): models, settings, attacks, benchmark notes
- Wiki: [How Herd works](https://github.com/Beovulfo/herd-sdlc/wiki/How-Herd-works), [Example](https://github.com/Beovulfo/herd-sdlc/wiki/Example), [Attacks](https://github.com/Beovulfo/herd-sdlc/wiki/Attacks), [Hooks and guard](https://github.com/Beovulfo/herd-sdlc/wiki/Hooks-and-guard), [Commands](https://github.com/Beovulfo/herd-sdlc/wiki/Commands), [Benchmark](https://github.com/Beovulfo/herd-sdlc/wiki/Benchmark), [Design and roadmap](https://github.com/Beovulfo/herd-sdlc/wiki/Design-and-roadmap)
- [Design eval](examples/design-eval/README.md), [requirements](docs/PRD.md), [changelog](CHANGELOG.md)

## Contributing

Questions: [GitHub Discussions](https://github.com/Beovulfo/herd-sdlc/discussions). Setup, checks and rules: [CONTRIBUTING.md](CONTRIBUTING.md).
New here? Try a [good first issue](https://github.com/Beovulfo/herd-sdlc/labels/good%20first%20issue).

## Status

Version 0.18.2 ([changelog](CHANGELOG.md)). The local autopilot works; CI tests Python 3.11, 3.12 and 3.13.
Not yet done: many live runs across project types, and issue-to-pull-request automation on GitHub.
Checks run as shell commands with your permissions: read a task file as you read code.

[![Star History](https://api.star-history.com/svg?repos=Beovulfo/herd-sdlc&type=Date)](https://star-history.com/#Beovulfo/herd-sdlc)

## License

[Apache License 2.0](LICENSE)
