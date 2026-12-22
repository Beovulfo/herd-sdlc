<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo.svg" alt="Herd" width="300">
  </picture>
</p>

<h3 align="center">Hand an agent a goal. Get back code and proof.</h3>

<p align="center"><strong>Shift left, with autopilot.</strong></p>

<p align="center">You write the goal and your success criteria. Herd runs the rest on autopilot and returns code plus evidence, as a pull request if you ask.<br>Checked on every change: on 8 real bug fixes with hidden tests, Herd 0.24.11 resolved 7 of 8. <a href="#how-we-know-it-works">How we know</a></p>

<p align="center">
  <a href="https://github.com/Beovulfo/herd-sdlc/actions/workflows/ci.yml"><img alt="tests" src="https://github.com/Beovulfo/herd-sdlc/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="license: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue.svg"></a>
  <img alt="python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue.svg">
  <img alt="Claude Code plugin" src="https://img.shields.io/badge/Claude%20Code-plugin-2e7d32.svg">
  <img alt="stars" src="https://img.shields.io/github/stars/Beovulfo/herd-sdlc">
</p>

Herd is a plugin for [Claude Code](https://claude.com/claude-code) and [Codex](docs/codex.md). The agent may say done only when **runnable checks prove your criteria pass**, and you get the code back with the **evidence**: command output, commit SHA, timestamps.

## Quickstart

```text
/plugin marketplace add Beovulfo/herd-sdlc
/plugin install herd@herd-sdlc
```

You need Claude Code or Codex, Python 3.11 or newer as `python3`, and a git repository; `herd pr` also needs `gh`. Then ask: `/herd:run Add a --json flag to the export command. Output must be valid JSON with every row.`

Add "and open a PR" to the request and Herd opens a pull request whose description is the evidence (needs `gh` and a GitHub remote); `[pr] open = true` in `herd.toml` makes it the default.
More: [Quickstart](https://github.com/Beovulfo/herd-sdlc/wiki/Quickstart).

## Ways to run Herd

Pick how much you want to watch. Either way, `herd done` decides when the work is finished.

| Autonomy | Start it with | Where it fits |
| --- | --- | --- |
| You watch | `/herd:run <request>` in Claude Code, or Herd's `run` skill in Codex ([install](docs/codex.md)) | on your machine, or a cloud session you chat with. Herd asks only before an irreversible step or a real trade-off |
| Nobody watches | `herd supervise --prompt "/herd:run <request>" -- claude -p {prompt} --output-format json` (or `codex exec`) | CI, scheduled or overnight runs, evals, locally or in the cloud. Adds limits, retries and hidden acceptance tests, judged from outside the session ([options](docs/how-it-works.md#supervising-an-unattended-run)) |

Where plugin hooks are not allowed, the [hook-free editions](docs/hook-free.md) work both ways, without the guard.

Open-weight models (experimental): point Claude Code at a local server with an Anthropic-compatible API, such as
LM Studio or llama.cpp. [Quick start and known issues](docs/evals-open-models.md#known-issues).

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/workflow-dark.svg">
  <img src="assets/workflow.svg" alt="How a Herd task runs: criteria, plan attacks, red first, build, break it, herd verify, herd done; guard hooks around the agent; herd supervise around it all">
</picture>

1. **You write the goal and criteria.** `herd init` opens a task on its own branch. Each criterion has a check: a shell command where exit 0 means pass. Your words are quoted verbatim and never weakened.

2. **The agent works in steps.** Checks must fail before any code. It plans 6 attacks on its own work, builds with tests first, then tries to break the result.

3. **`herd done` decides.** It refuses until every check passes on the current code, the existing test suite shows no regression, and the evidence is newer than the last edit.

4. **The harness keeps it honest.** Guard hooks stop the agent from skipping steps or editing Herd's records. For unattended runs, `herd supervise` adds limits, retries and hidden acceptance tests, and judges done from outside the session.

Small fixes and docs-only changes take shorter routes. Detail: [how it works](docs/how-it-works.md).

## Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/architecture-dark.svg">
  <img src="assets/architecture.svg" alt="Herd architecture: you, herd supervise, the coding agent with the Herd plugin, the herd CLI and its task records, the repository and GitHub">
</picture>

Herd is a small Python CLI on the standard library, plus a skill and hooks for the coding agent. Task state is plain files in `.herd/tasks/`. Each part: [architecture](docs/architecture.md).

## How we know it works

Herd holds itself to its own rule: a Herd version is better only when checks it cannot see say so.

- **Every push:** unit tests and a model of the task lifecycle run in CI.

- **Every plugin change:** 8 real bug fixes from Herd's history run with hidden tests. The gate fails on fewer fixes, more **false done** (Herd said done, the hidden tests fail), regressions or any test tampering.

- **Every version:** 43 bug cases from SWE-bench Verified, adversarial and synthetic; Herd's history cases wait for fixed hidden tests. Releases: the full suite of 96 cases.

Today, with Haiku: on the 8-case gate Herd 0.24.11 resolved 7 of 8, with 17% false done; on the 43 cases, run three times, Herd 0.24.19 resolved 128 of 129, with 0.9% false done ([results](evals/results/0.24.19/BASELINE.md)).
The strategy, metrics and every result: [evals](docs/evals.md). Herd against bare models: [benchmark](docs/how-it-works.md#benchmark).

## Status

Version 0.24.19 ([changelog](CHANGELOG.md)). CI tests Python 3.11, 3.12 and 3.13.
Not yet done: many live runs across project types, and issue-to-pull-request automation on GitHub.
Checks run as shell commands with your permissions: read a task file as you read code. Settings: [herd.toml](docs/how-it-works.md#settings).

## Learn more

- Wiki: [How Herd works](https://github.com/Beovulfo/herd-sdlc/wiki/How-Herd-works), [Example](https://github.com/Beovulfo/herd-sdlc/wiki/Example), [Attacks](https://github.com/Beovulfo/herd-sdlc/wiki/Attacks), [Hooks and guard](https://github.com/Beovulfo/herd-sdlc/wiki/Hooks-and-guard), [Commands](https://github.com/Beovulfo/herd-sdlc/wiki/Commands), [Benchmark](https://github.com/Beovulfo/herd-sdlc/wiki/Benchmark), [Design and roadmap](https://github.com/Beovulfo/herd-sdlc/wiki/Design-and-roadmap)
- [Running unattended](docs/how-it-works.md#supervising-an-unattended-run), [architecture](docs/architecture.md), [evals](docs/evals.md), [design eval](examples/design-eval/README.md), [requirements](docs/PRD.md), [changelog](CHANGELOG.md)

## Contributing

Questions: [GitHub Discussions](https://github.com/Beovulfo/herd-sdlc/discussions). Setup, checks and rules: [CONTRIBUTING.md](CONTRIBUTING.md).
New here? Try a [good first issue](https://github.com/Beovulfo/herd-sdlc/labels/good%20first%20issue).

[![Star History](https://api.star-history.com/svg?repos=Beovulfo/herd-sdlc&type=Date)](https://star-history.com/#Beovulfo/herd-sdlc)

## License

[Apache License 2.0](LICENSE)
