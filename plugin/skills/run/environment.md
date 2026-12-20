# Customer environment

The customer repository defines its prerequisites; the execution platform provisions them.
Herd validates and orchestrates. It does not interpret or launch a Dev Container, install project
dependencies, start services or change the execution platform's setup.

## Discover before intake

1. Read the customer's `AGENTS.md`, development instructions, existing `herd.toml`, manifests,
   lockfiles, Dev Container configuration and CI setup, when present. They define the project;
   Herd's conventions do not override them.
2. Run `herd preflight` from the customer project root. On Codex use the invocation in
   [codex.md](codex.md) (including `HERD_HOST=codex`). Read the JSON status, detected markers,
   command proposals and missing requirements. These are not evidence that checks pass.
3. If the task creates a worktree, the source checkout's report is only preliminary. `herd init`
   validates the actual new checkout. Run preflight there after intake, before defining criteria
   or continuing a reopened task. Use its result for the task.

## Configure a contract only when asked

Use the customer's existing project-root `herd.toml`. No contract is required. Do not silently add,
weaken or replace one in an unrelated task. When asked to configure Herd, propose requirements
from the customer's documented setup and actual commands, not from assumptions about its language.

Example for a project that already uses uv, Make and a pre-provisioned virtual environment:

```toml
[environment]
validation = "strict"
required_tools = ["uv", "make"]
required_paths = [".venv"]
build = "make build"
typecheck = "make typecheck"

[test]
command = "uv run --no-sync pytest"

[lint]
command = "uv run --no-sync ruff check {file}"
globs = ["**/*.py"]
```

- `required_tools` takes executable names on PATH, not shell commands, versions or flags.
- `required_paths` takes relative files or directories in the actual task checkout. Only require
  paths guaranteed to exist after setup, including when a task runs in its own worktree.
- Reuse the repository's `[test] command` and `[lint] command`; the latter is a per-file command.
  `build` and `typecheck` are optional command proposals. Add real commands to criteria when the
  task needs them; do not assume any proposal is available or has passed.
- A Node, Rust, Go or other project uses its own package manager, tools and paths instead.
- Never store credentials or secrets in the contract. The host manages them.
- Use `validation = "warn"` only when the owner explicitly wants advisory requirements.
  Strict is the default.

## If preflight reports a problem

| Status | Agent action |
| --- | --- |
| `unconfigured` | Continue; inspect real project commands. Do not invent a contract. |
| `requirements-present` | Continue; run the task's actual checks for evidence. |
| `warning` | Report missing entries and the explicit warn mode; continue if checks can run. |
| `blocked` | Stop intake and report the exact missing tools or paths and the required host setup. |

Malformed contracts are also refused. Do not delete requirements, change strict to warn, create
dummy dependency paths or relax success criteria to bypass an error. On Codex Cloud, the
customer's cloud environment setup must provide the runtime, dependencies and services; use the
repository's existing setup instructions. In a Dev Container, its normal provisioning process
does that. Locally, use the customer's normal development setup. Do not perform provisioning as
part of Herd preflight. If it is separately requested, treat that as a customer environment task.

After external setup, rerun `herd preflight` and retry `herd init` or `herd reopen`. Presence does
not prove versions, imports, service health or successful commands. The actual checks supply
that evidence; a passing preflight is never permission to mark a criterion as met.
