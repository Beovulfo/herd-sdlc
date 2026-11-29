<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo.svg" alt="Herd" width="300">
  </picture>
</p>

<h3 align="center">Hand an agent a goal. Get back code and proof.</h3>

<p align="center"><strong>Shift left, with autopilot.</strong></p>

<p align="center">You write the goal and your success criteria. Herd runs the rest on autopilot and returns code plus evidence, as a pull request if you ask.<br>Haiku + Herd 0.15.0 was fully correct in 6 of 6 runs of one task at $0.48 per run; Sonnet + Herd 0.14.14 cost $1.17 per run (3 runs). <a href="#benchmark">Benchmark</a></p>

<p align="center">
  <a href="https://github.com/Beovulfo/herd-sdlc/actions/workflows/ci.yml"><img alt="tests" src="https://github.com/Beovulfo/herd-sdlc/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="license: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue.svg"></a>
  <img alt="python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue.svg">
  <img alt="Claude Code plugin" src="https://img.shields.io/badge/Claude%20Code-plugin-2e7d32.svg">
  <img alt="stars" src="https://img.shields.io/github/stars/Beovulfo/herd-sdlc">
</p>

<p align="center">
  <img src="assets/demo.gif" alt="A real /herd:run session in Claude Code">
  <br><sub>A real session with Herd 0.14.1, sped up: Claude Sonnet 5.5 designs, a Claude Haiku 5.5 subagent builds. The one red output is red first: the checks must fail before any code exists.</sub></p>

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

## Benchmark

On the supermarket route benchmark, Haiku + Herd 0.15.0 solved 48 of 48 stores in 6 of 6 runs at $0.48 per run, next to $1.17 for Sonnet + Herd 0.14.14.

| Measure, latest | Haiku + Herd 0.15.0 (6 runs) | Haiku + Herd 0.14.14 (6) | Haiku + Herd 0.14.13 (6) | Sonnet + Herd 0.14.14 (3) |
| --- | --- | --- | --- | --- |
| Valid stores, of 48 | 48.0 ± 0.0 | 46.7 ± 2.1 | 32.0 ± 24.8 | 48.0 ± 0.0 |
| Runs with every store valid | 6 of 6 | 4 of 6 | 4 of 6 | 3 of 3 |
| Bad inputs handled, of 6 | 6.0 ± 0.0 | 6.0 ± 0.0 | 5.8 ± 0.4 | 6.0 ± 0.0 |
| Cost per run | $0.48 ± 0.10 | $0.59 ± 0.10 | $0.42 ± 0.13 | $1.17 ± 0.24 |
| Active minutes per run | 9.3 ± 0.9 | 11.0 ± 3.1 | 8.1 ± 1.3 | 26.3 ± 8.3 |

Mean ± sd. One task and few runs (6 per leg, 3 for Sonnet) limit these numbers.
The Sonnet leg ran on 0.14.14, not 0.15.0. Sonnet designs in every leg; Haiku builds in the Haiku legs.

Per-run data: [Benchmark wiki](https://github.com/Beovulfo/herd-sdlc/wiki/Benchmark). Method: [BENCHMARK.md](examples/supermarket-route/BENCHMARK.md).

### Earlier: with and without Herd

Haiku + Herd handled 6 of 6 bad inputs, Haiku alone 4.3.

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

Version 0.15.0 ([changelog](CHANGELOG.md)). The local autopilot works; CI tests Python 3.11, 3.12 and 3.13.
Not yet done: many live runs across project types, and issue-to-pull-request automation on GitHub.
Checks run as shell commands with your permissions: read a task file as you read code.

[![Star History](https://api.star-history.com/svg?repos=Beovulfo/herd-sdlc&type=Date)](https://star-history.com/#Beovulfo/herd-sdlc)

## License

[Apache License 2.0](LICENSE)
