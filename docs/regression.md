# Existing-suite regression gate

Acceptance criteria prove the requested change. The existing suite checks whether unrelated, already working
behaviour still works. Herd keeps these checks independent.

At `herd init`, Herd records the selected command and timeout in the guarded `start.json`. For a suite Herd can
run single tests from (the automatic unittest adapter and plain `pytest`), that is all: `herd init` runs nothing,
and the baseline is taken lazily. At `herd done`, after the usual evidence rules, Herd runs the suite once on the
current checkout. Then, in a temporary worktree of the start commit (with the tracked changes present at init),
it lists the tests there without running them and runs only those that do not pass now: failed, skipped or gone.
When every test passes now, that is a listing and no second run. For any other suite (a `[regression] command`, a
`[test] command`, `uv run pytest`), `herd init` runs it for at most 60 s and records each test's identity and
outcome, and `herd done` runs it again on the current checkout. A suite slower than that is taken at `herd done`
instead, from the start commit (see below). Nothing runs in the background. Either way, every test that passed at
the start must still pass.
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
timeout_s = 600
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

The default timeout is 600 s. The unittest adapter runs the whole suite one test module per process, as many at once as there are CPUs (at most 8; `HERD_REGRESSION_JOBS` sets it), then runs each module that had a failure again alone, its tests in their usual order, and keeps that result, so a failure that only came from another module running beside it does not refuse. A suite with a test outside the discovered test files (a doctest, say), or a test package that defines `load_tests`, runs serially. Separate processes share no state between modules: a test that only fails after a test in another module changed a global (a leak) passes in the parallel run. Set `[regression] parallel = false` to keep one process when the suite relies on that. On Herd's own 1410-test suite that took `herd done` from 455 s to 152 s. The runs on the start commit happen in a temporary worktree (where git cannot add one, as under Claude Code's sandbox, which denies writes in `.git`, a `git archive` of the commit committed as a fresh repository), with the worktree's own folder (and its `src/`) first
on `PYTHONPATH`, so an editable install of the modified checkout is not what they import. That worktree has no
untracked or ignored files: a test that needs one (a generated file, a local `.env`) fails there. If the agent's
change breaks such a test too, it counts as already failing, so give it a fixture in the repository. When Herd
cannot list the start commit's tests, or more than 200 would need a rerun, it runs the whole suite there instead.
A test that passes alone but fails in the full run (or the reverse) is compared by its result alone.

Plain `pytest` stops with exit 2 and reports no test when it cannot collect one file (the sandbox will not let it read
a `.env`, a test module needs a missing package). Then Herd lists the test files pytest can name on the current
checkout and on the start commit, runs them by name on both, past collection errors, and compares every test. A file
that loads at start and not now loses its passing tests, so it refuses. The report names the files that load in
neither, which are not compared. Doctests in an `__init__.py` do not run then. When no file can be named, a run gives no
report, or no test passes at start, the refusal stays and says why. In test ids, the checkout's own path reads `<checkout>`.

The start commit runs in a temporary folder and the finished code in the project's, where a sandbox may deny a file a
test reads (`.htpasswd`). So a test that passed at start and fails now runs again in a temporary checkout of the start
commit with the task's changes on it, then once more in the project's folder. Only when it passes there and still fails
here is it not counted, and the report names it. A real regression fails in both and refuses. Git has to tell every
changed file, so a submodule or a changed file that cannot be read keeps the refusal. A file the sandbox hides
altogether looks deleted, so the checkout goes without it: a test that needs it fails there too and still refuses. The checkout has no ignored files, so a
regression that comes only from an ignored file the agent wrote is named in the report, not refused. A baseline taken at
`herd init` ran in the project's own folder and gets no such second look.

Three things keep `herd done` from repeating work. Its evidence rules run before the task's added or changed test
files, the slowest rule, so a refusal for a changed check comes at once; and those files do not run again after
the suite, which already ran them. Before the whole suite, the suite's test files under 32 KB whose text names a
changed docs or config file (`.md`, `.json`, `.toml`, `.yml`, `.txt` and similar, by file name; at most 8, smallest
first, 30 s in all, each in its own process as in the parallel suite) run on their own, and a regression among them refuses at once (when the budget runs out, the files that ran still count); otherwise the whole suite decides
as before, so the verdict does not change. And a `herd done` on exactly the files that last passed the suite (by
content and mode, outside `.herd`, so a `git commit` of verified work keeps them) reuses that run instead of repeating it. Ignored files do not count (a local config the tests read), and a repository with a submodule
never reuses a run.

## Evidence and limits

`start.json` contains the baseline, `regression.json` the most recent attempted completion result, and
`evidence.md` the final regression status. Supervisor attempts retain their independent regression result.
A successful task with no supported suite still has no full-suite regression evidence. This does not replace
hidden acceptance tests, review, or CI. The suite runs the project's own code with the same permissions as
other Herd checks, not in an additional security sandbox. A suite that changes tracked files can make the
criterion evidence stale; keep suite output ignored or outside the checkout. Flaky tests can cause legitimate
refusals; diagnose the flake rather than guessing that a failure is harmless.
