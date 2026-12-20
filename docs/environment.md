# Customer development environment

Herd is an SDLC harness, not a development environment manager.

| Owner | Responsibility |
| --- | --- |
| Customer repository | Runtime versions, dependencies, setup instructions, Dev Container if used, and build and test commands |
| Execution platform | Provision the workspace, runtimes, dependencies, services, secrets, isolation and permissions |
| Herd | Discover proposals, check declared prerequisites, orchestrate the workflow and verify its criteria |

In Codex Cloud, configure and prepare the customer's cloud environment. In a VS Code Dev
Container, use its normal provisioning process. With a local coding agent, set up the project
locally. Herd uses the workspace it receives; it does not interpret or run Dev Container
configuration, install project packages, start services or change environment settings.

Agents running Herd must read the [shipped environment guide](../plugin/skills/run/environment.md)
before intake. It covers discovery, writing a contract when requested, and handling missing requirements.

## Read-only preflight

Run the plugin CLI in the customer project root (on Codex, follow the
[Codex invocation](../plugin/skills/run/codex.md)):

```sh
herd preflight
```

As elsewhere in the docs, `herd` is shorthand for `python3 <plugin-root>/scripts/herd.py`.
The command prints JSON with detected project types, environment marker paths, proposed
test/lint/build/typecheck commands, declared requirements and missing entries. Test and lint
proposals reuse `herd detect`; build and typecheck proposals come from declared npm scripts
or Makefile targets, or explicit configuration. These are candidates, not verified commands.
The report also lists executable names inferred from Herd's proposals and which are not on PATH.
These are advisory, even if a contract is strict. Unsupported project types can still use an explicit contract; there is no required stack.

## Optional contract

Use the existing project-root `herd.toml` (not a new config file). For example:

```toml
[environment]
validation = "strict" # Default. Use "warn" only when missing prerequisites are advisory.
required_tools = ["uv", "make"]
required_paths = [".venv"]
build = "make build"        # Optional command proposal
typecheck = "make typecheck"

[test]
command = "uv run --no-sync pytest"

[lint]
command = "uv run --no-sync ruff check {file}"
globs = ["**/*.py"]
```

Tool entries are executable names on PATH, not shell commands. Path entries are relative to
the actual project checkout and may be files or directories. Test and lint reuse their existing
configuration; an explicitly configured command takes precedence over detection proposals.
Since Herd 0.24.3, `herd verify` runs a declared `build` and `typecheck` at every verify (not red first), the
report shows them, and `herd done` refuses while one fails (rule `declared-check-failing`, issue #428). Detected
proposals (npm scripts, a Makefile) are not run: declare them here to require them.

The report status and exit code:

| Status | Meaning | Exit |
| --- | --- | --- |
| `unconfigured` | No required tools or paths declared; discovery only | 0 |
| `requirements-present` | All declared tool names resolve and paths exist | 0 |
| `warning` | Explicit warn mode; one or more prerequisites are missing | 0 |
| `blocked` | Strict mode; one or more prerequisites are missing | 1 |

A malformed contract is refused with exit 1. `herd init` and `herd reopen` check the
contract before writing task state, including quick and fix routes. For a new worktree the
check runs in that worktree, and a refusal rolls the new worktree and branch back.
If requirements are missing, configure the customer's environment and retry. Herd never
silently downgrades strict validation or installs a missing tool.

## Limits

Tool and path presence does not verify tool versions, package imports, credentials, service
health or that a command works. Use the platform's setup and validation scripts for those,
and Herd's normal criteria and evidence to prove task outcomes. Preflight runs no project
commands. The normal verification step still runs the repository's chosen checks; those
commands may have their own effects. Provisioning is not part of Herd's workflow.
