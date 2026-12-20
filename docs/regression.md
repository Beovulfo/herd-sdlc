# Existing-suite regression gate

Acceptance criteria prove the requested change. The existing suite checks whether unrelated, already working
behaviour still works. Herd keeps these checks independent.

At `herd init`, Herd records the selected command, timeout and each test's identity and outcome in the guarded
`start.json`. It runs in the task's checkout, before the build. At `herd done`, after the usual evidence rules,
Herd runs that same command against the current checkout. Every test that passed at init must still pass.
A failure, skip or missing test ID is a regression and names that test in the refusal. Already failing and
skipped tests do not themselves block completion. The existing rules about changed test files and criteria
still apply. `herd supervise` independently checks the suite after the agent exits; it does not trust an agent's
claim that `herd done` succeeded. The supervisor caps the check by its remaining time budget.

## Configuration

Automatic detection covers Python repositories with a conventional test location and a pytest project marker
(including `uv run pytest` for uv), or a package-style unittest suite at `tests/__init__.py` with test files.
An existing `[test] command` for pytest is reused with JUnit reporting. Use an explicit `[regression] command` to choose the correct full suite for your project, including non-Python runners:

```toml
[regression]
command = 'pytest --junitxml="$HERD_REGRESSION_REPORT"'
timeout_s = 300
```

The command runs in the project root and must write a complete JUnit XML report to the temporary path
provided in the `HERD_REGRESSION_REPORT` environment variable. It must exit 0 for no failures or 1 for test
failures (not for infrastructure failures), report stable, unique class/name IDs, and include all tests.
No results, invalid XML, duplicate IDs, inconsistent totals, unsupported exit codes and a timeout are refusals.
The timeout is an integer from 1 to 3600 seconds, applied independently to baseline and completion runs.
The command and timeout are frozen at init; changing project configuration later cannot bypass the check.

For a project with no supported discoverable suite, Herd explicitly records **not checked** (not a pass);
configure a report-producing command for another runner. To consciously opt out before opening a task, set
`[regression] enabled = false`. Older tasks without a baseline are explicitly not checked so they remain
resumable. If a configured or automatically selected suite cannot produce its baseline at init (a timeout on a
loaded machine, say), `herd done` runs the frozen command once more in a temporary worktree of the task's start
commit, never on the modified code, and keeps that baseline in `start.json` when it succeeds. Uncommitted changes
present at init are not in that commit. If it still fails, fix the environment or configuration and start a fresh
task from the original pre-change checkout. Never take a new baseline from already modified code just to pass the
gate.

`herd done` can take as long as the suite: agents should give that call a long shell timeout and wait for it.

## Evidence and limits

`start.json` contains the baseline, `regression.json` the most recent attempted completion result, and
`evidence.md` the final regression status. Supervisor attempts retain their independent regression result.
A successful task with no supported suite still has no full-suite regression evidence. This does not replace
hidden acceptance tests, review, or CI. The suite runs the project's own code with the same permissions as
other Herd checks, not in an additional security sandbox. A suite that changes tracked files can make the
criterion evidence stale; keep suite output ignored or outside the checkout. Flaky tests can cause legitimate
refusals; diagnose the flake rather than guessing that a failure is harmless.
