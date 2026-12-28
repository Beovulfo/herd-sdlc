# Changelog

All notable changes to Herd. Versions follow `plugin/.claude-plugin/plugin.json`.

## 0.24.25

- Codex and Claude Code now share criterion snapshots, verdict validation and evidence checks. Codex users can opt into a dedicated [reviewer profile](docs/codex.md#independent-review).
- Set an optional `review` model independently of `build`. A reported model mismatch is visible in the final report. Host configuration controls model selection.

The [Claude Code smoke run](https://github.com/Beovulfo/herd-sdlc/actions/runs/52304537370) resolved seven of eight cases. Herd accepted only those seven. [Codex validation](docs/evals.md#11-results) used replayed events.

## 0.24.24

- Record independent reviewer starts and completed verdicts against the reviewed criteria. Supported findings need distinct passing checks at completion.
- Separate reviewer calls from completed reviews, repository command attempts by shell outcome, and newer-code matches from matches to the benchmark fix.

## 0.24.23

The guard accepts escaped Markdown backticks in a double-quoted `herd init --request` (#475).
It still checks real command substitutions, including nested ones.

## 0.24.22

The full Claude run skill requests a read-only independent review of fix and standard criteria before building.
The reviewer proposes counterexamples. Other hosts explicitly identify self-review. Acceptance rules stay unchanged.

## 0.24.20

The one false done of the 0.24.19 baseline, and two refusals of correct fixes (`evals/results/0.24.19/BASELINE.md`).
Checked on the stored runs and with unit tests; no new live runs yet.

- A `herd note --test-change` must explain the test it changes. It names each changed test, quotes at least four words
  in a row of the request that touch what that test checks, and says in its own words why the test is now wrong. The
  file and any quote used to be enough: a run that fixed the wrong place quoted the task's title and rewrote a test
  about something else (adv-pytest-no-tests-ran). The refusal gives the note to write, says what the last one lacks,
  and says that a test that contradicts the change may mean the fix is in the wrong place. A note in the old form is
  refused, so a task that is open during the update has to log it again.
- A skip named inside a string is data. `["@unittest.skip", "@pytest.mark.skip"]` in a new test counted as a skip added
  to its file (pytest-10081; pytest-7236 and pytest-7432 met the same refusal). Skips in code count as before, in new
  tests too.
- Two human criteria frozen with one `-k <pattern>` check can be split. Herd asked for the split and then refused it
  (sphinx-8595). Each may now run a test whose name holds the pattern, or a longer pattern, while some criterion still
  runs the whole frozen check, so nothing it proved is lost.

## 0.24.19

The two refusals seen on sphinx-8595 in the 0.24.17 rerun. No live run of that case has been accepted yet: the first fix
is shown on a stored run (`evals/results/0.24.19`).

- `herd done` runs the start commit in a temporary folder and the finished code in the project's folder. A test that
  reads a file the sandbox denies only in the project's folder (`.htpasswd`) then looked like a regression, whatever
  the change was. A regressed test now runs again in a temporary checkout of the start commit with the task's changes
  on it, and once more in the project's folder. Only a test that passes there and still fails here is not counted, and
  the report names it. A real regression fails in both and is refused as before; so is a flaky test, and every case
  where Herd cannot tell (git fails, a changed file cannot be read).
- At medium and high risk the first `herd verify` refuses an other-reading note with no `--cases`, and says which
  folder to write. It used to pass, and `herd done` asked for the folder later, when the guard no longer lets the
  agent create it.

## 0.24.18

On the standard route, `herd done` refused 3 of 12 correct fixes because the builder had corrected a wrong test the
designer wrote (evals/results/0.24.15/STANDARD.md). Why the original test fails now decides.

- A test file the task wrote before its red run, and weakened after it: the `herd-judge` subagent runs
  `herd judge-brief`, which runs the original test on the finished work, in a copy, and says why it fails. The judge
  runs on the design model, reads the request and gives a verdict: `test-wrong` (the change may stand), `code-wrong`
  or `too-loose` (refused). The SubagentStop hook reads the verdict from the judge's own log, ties it to both
  versions of the file and logs it as a decision, so it shows in the report and the PR.
- Still refused: a change when the original passes, when Herd cannot run it, or with no verdict. A `code-wrong` verdict
  on an original test stands: a second judge does not lift it, restoring the test and fixing the code does.
- The original runs with the project's test command. Where the `pytest` command does not exist (a checkout of pytest
  itself), Herd runs `python -m pytest`.
- Tests that existed at `herd init` keep the strict rule. So do Codex and the hook-free editions, which have no
  subagent whose words Herd can read, and tests that are not Python.
- `herd verify --red` no longer says to tighten the check of a human criterion that already passes: that verify freezes
  the check, and `herd done` refused the change it asked for (adv-178-terse).

## 0.24.17

- A bug report's environment lines are no longer read as success criteria. Herd took the first list after an
  `Expected behavior` heading, so when that section was one sentence, the "- OS: Mac" list of the next section became
  human criteria that no check can prove (sphinx-8595, refused in every run). An `Expected` section now ends at a
  report section called Environment, System info, Version info, Your project, Screenshots or Additional context. A list
  under `Success criteria` or `Acceptance criteria` is read as before, and so is a list after any other line.

## 0.24.16

Six of the correct fixes `herd done` refused in the 0.24.15 eval, traced in their transcripts. No refusal is dropped:
each change lets a run show what the gate asks for.

- A pytest suite that stops while it collects (exit 2: a file the sandbox will not let it read, a test module that
  needs a missing package) gave no result, so `herd done` refused every such task (flask-5014, sphinx-9367). Herd now
  runs the test files pytest can name on the current checkout or on the start commit, by name, on both, and compares
  test by test. A file that loads at start and not now is a regression. The report names the files that load in
  neither. With no file named, no report or no test passing at start, the refusal stays and says why. A JUnit report
  whose totals count two errors of one file (a module and its doctests) is read as complete.
- A test id that holds the checkout's path (a parameter built from `__file__`) no longer looks missing on the start
  commit (requests-5414).
- Fix route, no check failed at the first verify because the code came first (pytest-7236, sympy-19954):
  `herd verify --counter` on the finished work can now show the fix. C1 must pass in a copy with the change and fail
  in a copy with the old code, and a `herd note --late-red` must say why. The refusal says so. A check that cannot
  run, times out or runs no test proves nothing.
- `herd verify --counter` puts the copy's own code first on `PYTHONPATH`, so an editable install of the working tree
  is not what the checks import.
- Fix route: `herd verify` says when an agent-proposed check other than C1 failed before the fix too and may be
  narrowed, and the fix reference says to leave tests that cannot run here out of a check before it is frozen.
- Eval harness: a run's venv put `work/` ahead of `PYTHONPATH`, so the start commit's tests imported the changed code
  and a regression could pass for an old failure. It now comes after `PYTHONPATH`. Runs on an instance venv before
  0.24.16 had this fault.

## 0.24.15

`herd done` refused 22 correct runs in the 0.24.14 eval. Most refusals came from something frozen at the first
`herd verify` that the run could no longer repair. These refusals now come at the first verify, before anything is
written, so the run can still fix the cause.

- Rule `red-broken-check` (group red-first): at the first verify, a failing check that could not run at all is
  refused, so it is not frozen as red. That covers `Operation not permitted`, a failed `mktemp`, a command name the
  shell cannot find (exit 127), a file that is not executable (exit 126), and an import that found only a folder
  (`unknown location`). A missing program file or module still counts as red: a new program's check fails that way
  until the code exists. On 0.24.14, adv-duration-format and four history runs froze such a check and could not
  finish.
- The first verify refuses an other-reading note with no `--example` (rule `program-missing`). After that verify
  the note and the owned cases are frozen. Five SWE-bench runs logged other-reading without an example and stalled
  on the freeze. The other programs (`--refuses`, `--cases`) can still be added later.
- The `--refuses` message for one-bad-part says what the command must do (run the program on the broken entry, exit
  1 to 125 with a message) and how to call a hook.
- Criteria skill: write a temporary folder as `mktemp -d "${TMPDIR:-/tmp}/herd.XXXXXX"`. macOS's `mktemp` ignores
  `TMPDIR`, so a bare one fails in Claude Code's sandbox.
- Adversarial skill: try the inputs next to the named ones. "Like X" reruns X's test inputs, two named conditions
  get one case together, and special tokens are tried inside quotes and next to a redirect. Every false done on
  0.24.14 had tests that tried only the named inputs.

## 0.24.14

Rule group `request-spec`. In the 0.24.12 eval, 3 of 5 false dones left a behaviour the issue stated with no criterion,
and `herd done` passed. On the 15 bug-track cases that 0.24.12 got wrong (one Haiku run each), false done was 3 on
0.24.13 and 1 with this rule, for about the same cost (8.84 against 9.51 USD); the rule never refused at `herd done`.

- `herd done` refuses when a sentence listed under a `Behaviour`, `Exact output` or `Requirements` heading of the
  request is quoted by no criterion (rule `request-spec-missing`; any source counts, and a `human-change` note drops
  it), or when two such items are quoted only by criteria that run the same checks (rule `request-spec-shared`).
  `herd verify` and `herd check` warn first.

## 0.24.13

`herd done` stops refusing correct fixes, from the traces of the 0.24.12 full eval, where it refused 16 of the 28
resolved SWE-bench runs and 9 resolved bug-track runs.

- Fix route: a regression suite at `herd done` (a recorded or lazy baseline) is the guard of the existing behaviour,
  so no check has to pass at the first verify. Without a suite, the first verify refuses when no check passes and
  writes nothing, so the task can still add the guard. Before, `herd done` refused with "no check passed at the first
  verify" after red.json was frozen, and nothing could clear it: 13 of the 16 SWE-bench refusals, each with a module
  guard that failed only because the module already held the new failing test.
- An added or changed test file runs with the project's Python (`.venv`, `venv`, else `python3` on PATH), not with
  Herd's own (sympy-13551: no mpmath).
- With a regression suite, a changed test file that existed at the start and fails is judged by the suite, which
  compares each test with the start commit (requests-5414: tests that need the network failed there too). `herd done`
  still refuses it when the suite did not run that file.
- A `skip` or `xfail` inside a multi-line string of a Python test file (a test that writes a test file) is not a
  skip added to the existing tests (pytest-7490, pytest-7236, pytest-10081).
- The fix route skill says that herd.toml `[models]` can name a designer model, which `herd done` then requires;
  four bug-track runs stopped there because the skill said every step runs on Haiku.
- Eval: adv-178-terse and herd-199 now state the behaviour their hidden tests check (process substitution and the
  other wrapped pushes; the `Agent: recovered` note), as was done for herd-184.

## 0.24.12

Fixes from the 0.24.11 smoke, where `herd done` passed in 6 of 8 runs.

- The run-first pass keeps the failures it found when its 30 s budget runs out. In herd-173 the docs test found the
  version failure in 0.2 s, then a slow test file used up the budget and the whole result was dropped.
- The guard lets an edit restore one human check while another one is still changed. herd-pr144 changed two with a
  shell write; `herd done` asked to restore both, and the guard denied each single restoring edit, so the run gave up.
- The refusal for a missing `--refuses` on one-bad-part (and bad-input) names the way out when no such input can
  exist: the whole attack as `n/a: <reason>`. Two runs gave up without it.

## 0.24.11

`herd done` stops repeating work (the 0.24.10 smoke).

- The task's added or changed test files, the slowest evidence rule, run last and only when no cheaper rule refuses,
  and not again after the suite, which already ran them. A passing `herd done` ran them three times; herd-173 waited
  112 s for them before a changed criterion check refused it.
- A `herd done` on exactly the files that last passed the suite (by content, outside `.herd`) reuses that run. After
  a pass on uncommitted work, herd-173 committed and paid 256 s for the same suite again.
- Before the whole suite, the small test files whose text names a changed docs or config file run first (at most 8,
  30 s), and a regression among them refuses at once. Three smoke runs bumped `plugin.json` but not the README and
  waited 1.5 to 3.5 minutes for the suite to say so; those tests take about 0.2 s.
- `herd note --open` needs `--limits <criterion id>` or `--limits none`, and `herd done` refuses while an open
  note limits a human criterion (rule `open-limits-human`, group human-criteria). herd-173's agent logged that printf
  with a redirect still counted as evidence, against its human criterion C1, and Herd said done.
- Skills: the criteria skill asks for the kept case the change touches most (herd-184 tested a pushed `feature`
  branch, not a pushed task branch, and broke the latter); the run and evidence skills name `--limits`.

## 0.24.10

Faster `herd done`, and the eval stops asking agents for extra full-suite runs.

- The unittest adapter runs the whole suite one test module per process, as many at once as there are CPUs (at most
  8; `HERD_REGRESSION_JOBS` sets it), and merges their reports. A module with a failure then runs again alone, its
  tests in their usual order, and that result is kept: a failure that holds in a serial run decides, one that came
  only from another process running beside it does not. A suite with a test outside the discovered test files (a
  doctest, a `FunctionTestCase`) or a test package with `load_tests` runs serially, as before. A module that cannot be imported is no report, as before. Separate processes share no state between modules, so a failure that only comes from another module's leaked global passes; `[regression] parallel = false` keeps one process. On Herd's own 1410-test suite in the cloud container, `herd done` went from 455 s to
  152 s, with the same verdict. In the 0.24.8 smoke it took 5 to 7 minutes per call.
- Evals: the harness note of history and adversarial prompts no longer asks for one full parallel suite run at the
  end. It now says never to run the full suite or a timing script, since `herd done` runs it once. In the 0.24.8
  smoke every extra full-suite run (1 to 4 per case) came from the main agent following that note, and herd-173 hit
  the 30-minute cap.
- Evals: each record counts `suite_runs`, the Bash calls that ran a whole suite or a timing script outside `herd
  done`, and the report adds "Suite runs per run".

## 0.24.9

- The run skill tells the agent never to run the whole suite or a timing script itself, even when the project's
  instructions say to: `herd done` runs the suite once. In the 0.24.8 smoke, herd-173 ran Herd's own suite twice
  (356 s and 330 s) and `tests/check_test_seconds.py` (270 s) before `herd done` ran it a third time, and hit the
  30-minute cap (issue 451).

## 0.24.8

Two fixes found by the CE smoke on 0.24.7.

- The start-commit run at `herd done` no longer needs `git worktree add`. Under Claude Code's sandbox, which denies
  writes in `.git`, it failed, and `herd done` refused correct work with "git could not add a worktree of the start
  commit". Herd now falls back to a `git archive` of the start commit, extracted into a temporary folder and
  committed there as a fresh repository, so tests that read git still find one. A refusal now says why git failed.
- The default regression timeout is 600 s (was 300 s). Herd's own 900-test suite took about 300 s at `herd done`
  with six eval runs at once, so it timed out and the run lost a full suite run.

## 0.24.7

- Faster runs: `herd init` no longer runs the regression suite when Herd can select single tests from it (the
  automatic unittest adapter and plain `pytest`). `herd done` runs the suite once; then, in a temporary worktree of
  the start commit, it lists that commit's tests without running them and reruns only the ones that do not pass now
  (failed, skipped or gone). A start-commit pass that no longer passes, and a failing test the start commit did not
  have or skipped, are refused as before; a test failing at the start too stays allowed. When every test passes, a run
  pays for one suite run plus a listing instead of two suite runs, and `herd done` no longer waits for a background
  baseline (issue 451). Start-commit runs put the worktree first on `PYTHONPATH`, so an editable install of the
  modified checkout cannot stand in for the start code. A `[regression]` or `[test]` command, and `uv run pytest`,
  keep the baseline at init, up to 60 s.
- Fix: the background baseline of 0.24.6 is gone. Under Claude Code's macOS sandbox its detached process could not
  rename its result into place and died, so `baseline.json` stayed "running" and every `herd done` waited its full
  300 s and refused (9 to 21 minutes lost per run in the 0.24.6 smoke). A suite over the 60 s init budget is now
  taken at `herd done`, synchronously, from the start commit plus the tracked changes present at init. A task started
  on 0.24.6 with a background record is taken again the same way.

## 0.24.6

Three gate gaps closed in code, found in the CE smokes and the end-to-end review.

- A slow regression suite no longer holds `herd init`: init waits at most 60 s for the baseline, then the baseline
  finishes in the background, in a temporary worktree of the start commit plus the tracked changes present at init
  (`git stash create`). `herd done` waits for its `baseline.json`, up to the suite's `timeout_s`, and takes the
  baseline again itself only when that process is gone without a result. In the 0.24.4 smoke, herd-173 lost 300 s at
  init and hit the 30-minute cap.
- After the first verify the guard denies an edit tool (Edit, Write, MultiEdit) that changes the check of a human
  criterion in `task.toml`, and names the check to keep (rule `guard-human-check`). Before, the edit went through and
  `herd done` refused it (`human-check-changed`) with a way out only the human could give. A `herd note
  --human-change` for that id, and narrowing a shared human check, are still allowed. The `herd done` refusal now
  prints the frozen check, so a shell edit can be undone without asking.
- A pull request that `herd pr` made a draft for red or running checks is marked ready by Herd once every check is
  green, on the next `herd pr` or `herd verify` (state file `pr-ci-draft`, guarded). Before, it stayed a draft and
  the agent had to run `gh pr ready`. A draft asked for with `--draft`, or made by a person, stays a draft.

## 0.24.5

- Fix (found by the CE smoke on 0.24.4, herd-184): a check with a long inline program, such as
  `python3 -c "<code>"`, crashed `herd verify` with `OSError: File name too long`. The file hashing added in 0.24.3
  (#412) read every word of a check as a path; a word that cannot be a file name is now skipped.

## 0.24.4

Skill text from the review against Addy Osmani's "Testing for coding agents" (issues #424, #425, #427, #429). No CLI change.

- Evidence skill: with no `[regression] command`, draft at most 5 critical user journeys (the ones you would want to
  be woken up at night for), each with its failure variants, for the human to confirm; the confirmed set becomes a
  `[regression] command` proposal or human criteria (#424). Integration checks use real services, mocking only what
  cannot be controlled; end-to-end checks seed data per test, select by label, stay hermetic and wait for a condition,
  never a fixed `sleep` (#427).
- Criteria skill, rule 6: each threshold or comparison in the request is tested at, just below and just above it, as
  given and expected values, and a failing check prints the expected and actual values (#425).
- adversarial.md: each property is paired with one that rules out the trivial answer; generated cases use
  `random.Random(seed)`, print the seed and shrink a failure to its smallest case (#429).

## 0.24.3

Coverage, evidence identity and lifecycle locks: more ways `herd done` or `herd supervise` passed work that was not
proven, two refusals of correct work, and races between lifecycle commands. Each fix has a test that fails on 0.24.2.

- The regression check blocks a test that newly fails, not only a lost pass: one the init baseline never saw (a test
  registered only once the work exists, a new parameter) or saw skipped. Tests that already failed at init stay
  allowed (#416).
- `herd supervise --acceptance-ids FILE` lists the hidden tests that must run. The acceptance command writes a
  per-test report (JUnit XML or JSON) to `$HERD_ACCEPTANCE_REPORT`, and acceptance passes only when every listed id
  passed in it; a run that never collected `hidden.py` is no longer complete. Without the file the report says which
  tests ran is not checked, and a passing run that ran zero tests never passes (#415).
- A check or attack that changes a work file while `herd verify` runs (`grep -q good result && printf bad > result`)
  is refused at `herd done` (rule `checks-changed-work`): the evidence would describe files that are gone. New
  untracked files the checks write (scratch output) and interpreter caches are allowed, on every later verify too.
  `herd verify` now reads `git status` once before the checks as well (#413).
- A gitignored file that a criterion's check names (`grep -qx good result` with `result` ignored) is hashed into the
  evidence: a change after verify makes it stale. Secret files (`.env`, keys) are never hashed (#412).
- The design check no longer refuses a session that designed on the design model when the Bash sandbox hides the
  session log from `herd done` (`denyRead` on the home folder): the pre-init hook, which runs outside the sandbox,
  records the session's model changes, and `herd done` reads those (#442).
- An other-reading attack that fails on the frozen-note rule names that fault and `herd note --owned-changed`, not
  "its command fails" plus an `--example` demand. The adversarial reference says an API whose inputs are program
  values sets `inputs = []` and logs other-reading as `n/a:` before the first verify (#443).
- `herd done` refuses a cancelled task, even with green evidence, and leaves the cancel record as it is. It clears
  `.herd/active` only when it names the task being finished, so `herd done a` after task b started keeps b's guard.
  Init (from its "another task is active" check to its write of `.herd/active`), cancel, reopen and done's last check
  and write take turns on `.herd/lifecycle.lock`: of two overlapping inits in one checkout the second is refused, and
  a cancel that lands while `herd done` runs its checks wins, with no `evidence.md` written. The TLA+ model in
  `tests/tla` now expects every invariant to hold on the code (#431, #417).
- Test files the task writes before its red run are copied to `red-tests.json` (guarded Herd state) at the first
  verify. `herd done` refuses one whose checks were later removed or changed, or that gained a skip, with the same
  `herd note --test-change` way out as existing tests (rule `existing-tests-changed`). Test files written after the
  red run, and added assertions, stay free (#420). A test proves that an existing test whose assertion values were
  rewritten is refused too (#439).
- Every final report (on its Limits line), `evidence.md` and PR body say what Herd does not check (whether it is
  worth building, UI and UX, maintainability, security) and list the changed files under `[floor] high` paths for
  the reviewer (#426).
- `herd note --fixed "..." --check "<cmd>"` keeps a lesson as a test: every verify runs it, the report shows its
  status, and `herd done` refuses while it fails (rule `fixed-check-failing`). The report lists fixed notes with no
  test. Herd still writes nothing outside `.herd/` (#423).
- `herd verify` runs the `typecheck` and `build` commands `herd.toml` `[environment]` declares, not red first; the
  report shows them, and `herd done` refuses while one fails (rule `declared-check-failing`). Projects that declare
  neither see no change (#428).
- A check that passes on one verify and fails on another of the same work (same content id, task.toml, inputs and
  named files, as `herd verify --fresh` shows) is marked flaky. `herd verify` says so, the report lists it, and
  `herd done` refuses it until `herd note --fixed "<id>: <the cause>"` (rule `flaky-check`). A status change that
  follows a change to the work is not a flake (#421).
- `herd verify --counter` breaks it on purpose: in a temporary copy (the working tree is never written) it puts the
  task's changed code files, not tests, back as they were at `herd init` and runs every criterion check and attack
  command there. The report lists the checks that still pass, which do not show the change; at high risk (and for C1
  on the fix route) `herd done` refuses them (rule `passes-without-change`) (#422).

## 0.24.2

The completion gate: `herd done` (and `herd supervise`, which decides with it) no longer passes work that is not
proven. Each fix has a test that fails on 0.24.1.

- A check that passes but ran zero tests, or skipped every test it found (unittest `skipped=N` of N, a pytest
  summary with only skips, jest `N skipped, N total`), no longer proves its criterion: `herd done` refuses it (rule
  `zero-tests`), and refuses a task with no criterion proven (rule `none-proven`). Before, zero tests was a warning
  and an empty run could finish with "Proven 0 of 1" (#410).
- Quick route: `herd done` refuses a passing check that did not fail at the first verify, or whose command changed
  after it (rule `quick-red-unproven`). A request already met before any change is finished with a `--late-red`
  note that says why. `red.json` now records which criteria failed (#411).
- `red.json` and `frozen.json` are hashed into the evidence: one that changes or goes missing after
  `herd verify` makes `herd done` refuse, and a lost `red.json` is never rewritten from the finished code (#414).
- `herd status` applies every rule of `herd done` except the regression suite run, and says `verified:` until
  `herd done` has passed, `done:` after it (#418).
- `herd note --check "n/a: ..."` is refused with the right form for an attack that cannot apply (#335).

## 0.24.1

From the CE smoke run on 0.23.5 (`evals/results/0.23.5/ce-smoke/`): the regression rerun added in 0.23.4 timed out
at 300 s on a loaded machine and then refused every later `herd done`, and one agent waited on a backgrounded
`herd done` until the 30-minute cap.

- A baseline that was unavailable at `herd init` is no longer a dead end: `herd done` runs the frozen suite command
  once more in a temporary worktree of the task's start commit (never on the modified code) and keeps it in
  `start.json` when it is recorded. A second failure is still a refusal, with both reasons.
- The run skill tells the agent to give `herd done` a 600000 ms (10-minute) shell timeout and wait for it, never in the background.

## 0.24.0

- The docs route (#227): `herd init <slug> "<goal>" --docs "<check>"` starts a task that changes documentation only.
  It has no design step, no second look, no six attacks and no `inputs`, and may have several criteria. Red first
  stays: `herd done` refuses when no check failed at the first verify. `herd status` prints `Design: none`.
- Every `herd verify` on a docs task reads the changed paths since `herd init`, deleted files included. Markdown,
  reStructuredText, AsciiDoc and images are allowed; code, config, tests, dot-folders, agent instruction files
  (`SKILL.md`, `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) and the globs of the new `herd.toml` `[docs] code` key make
  `herd done` refuse, as do changes that cannot be told. New rule group `docs-route` (`docs-not-prose`,
  `docs-red-failed`). The route is kept in `start.json`, so editing `task.toml` cannot leave it.
- `herd reopen --standard <slug>` also turns a docs task into a standard task in place.
- Run skill: step 1 names the docs route; new reference file `skills/run/docs.md`.
- The `docs_route` eval is no longer proposed: 3 of 3 live Haiku runs on this branch (commit d1e9d8b) took the
  docs route and passed, 0.036 USD in total.

## 0.23.5

Hardening from an end-to-end review: every fix has a test that fails on 0.23.4.

- Evidence: `herd done` no longer passes on a tree the checks did not see. Outside git, the fingerprint now hashes
  the files (it was constant). An edit inside a submodule or a nested repository is seen. An attack note logged after
  `herd verify` makes the evidence stale. A check that prints bytes that are not UTF-8 is recorded, not an error. A
  timed-out check is stopped with its whole process group.
- State files: an unreadable `evidence.json` or `notes.jsonl` line, `criteria` that are not tables and a bad
  `timeout_s` give one message naming the file or field, never a traceback.
- Guard: a folder named like a state file (`cancelled`) and a `herd.toml` that is not UTF-8 no longer switch the guard
  off. Shell writes it now sees: `unlink`, `shred`, `find -delete` and `-exec`, `perl -i`, `patch`, `cp`, `mv`, `ln`
  and `install -t DIR`, shell globs and brace lists (`rm .h*/active`, `.herd/{active,x}`), `stdbuf` and `builtin`
  wrappers, `cd --` and `git -C DIR` from outside the project. A command too long or nested too deep to read is denied
  during a task instead of timing out the hook. `git push -n` (a dry run) is allowed. After /herd:run, reading a
  file whose name starts with a, w or x is no longer taken for a write, and escaped quotes no longer hide one.
- Hooks: every hook reads its input through one helper and exits 0 on bad input (the lint hook raised on a
  non-object input, a non-string path or a string `timeout_s`). The pre-init hook finds the slug after
  `--quick "<check>"` and follows `cd` along the chain.
- `herd supervise`: the acceptance tests are never written through a linked folder (they could land in the
  checkout); its command and anything the agent left running are stopped with their process group; SIGINT or
  SIGTERM while the task is checked ends the run as cancelled (exit 3) with the record written; a task finished
  before the run is not picked up by a re-verify; `--json` prints only the report (the agent's output goes to
  stderr); a console that cannot show the agent's output no longer stalls the agent; named pipes in the tree are
  skipped.
- `herd pr`: every `gh` and `git push` call has a timeout, and an empty `gh pr create` output is a message. The
  red-CI message names `gh pr ready` for after the fix.
- Smaller code: one reader for herd.toml's lenient sections, one hook-input reader, one process-group kill shared
  by verify, the regression suite and supervise, and one list of hook verbs.

## 0.23.4

- `herd init` records the existing suite's per-test outcomes and the command in guarded `start.json` (#400).
  `herd done` and the external supervisor rerun that exact suite and refuse when a previously passing test
  fails, disappears or is skipped. Existing failures alone do not block completion. A missing, incomplete or
  timed-out configured report is a refusal, not passing evidence.
- Automatic pytest and package-style unittest discovery; other runners can provide JUnit XML with
  `herd.toml` `[regression]`. No supported suite, disabled policy and legacy tasks are explicitly not checked.
  The default timeout is 300 seconds per invocation; see [regression settings](docs/regression.md).

## 0.23.3

- `herd preflight` reports project markers, check command proposals and declared missing tools or
  paths, without running a command, installing dependencies or starting services. The repository
  defines its environment; the execution platform provisions it.
- Optional `herd.toml` `[environment]` requirements are checked in the actual task checkout
  before `herd init` or `herd reopen` writes task state. Strict mode refuses missing entries;
  explicit warn mode reports them and continues. No contract means no new prerequisite gate.
  Presence is not proof of versions, imports, service health or passing tests. See
  [Environment contract](docs/environment.md).

## 0.23.2

Two false blocks in the 0.23.1 shell-write guard, found by the full CE run on 0.23.1 (herd-116 rerun).

- `$VAR` in a Bash command is expanded from the environment. `cd "$TMPDIR" && printf x > m.py` was read as a
  write to a folder named `$TMPDIR` inside the project and denied before `herd init`. A variable left unset is an
  unknown folder, not the project: relative writes after `cd` into it are not counted.
- `herd init`, `reopen` and `done` count as run only when `herd.py` (or `herd`) is a word of a command followed by
  the verb. A grep for the text "herd done" was read as a passing `herd done`.

## 0.23.1

- The guard's `herd init` first rule (guard-init-first) and its after-`herd done` rule (guard-done-final) now see
  shell writes, not only the edit tools. In three Sonnet eval runs (herd-pr1, herd-118, herd-125) every edit went
  through Bash (`sed -i`, a python heredoc), so the guard never fired and `herd init` was skipped. While a
  /herd:run session has no successful `herd init` or `herd reopen`, a Bash command that writes into the project is
  denied: redirections (`>`, `>>`), `sed -i`, `perl -i`, `tee`, `cp`, `mv`, `rm`, `touch`, `git apply`, `patch`,
  and inline python, node or ruby code (`-c`, `-e`, a heredoc) that writes files. Read-only commands, test runs,
  writes outside the project (`/tmp`) and herd's own commands pass. A script file that writes is still not seen.

## 0.23.0

Runtime reliability for unattended runs (issues #383, #384, #385, #386).

- `herd supervise --attempts N --max-minutes M --max-cost USD | --max-tokens T` (#385). One deadline over all
  attempts; at it the agent's process group gets SIGTERM, then SIGKILL after `--grace`. Cost is read only from the
  agent's structured output (Claude Code `total_cost_usd`, `codex exec --json` `turn.completed` tokens), else it is
  `unknown` and the limit is not enforced. A run over a limit is never complete and exits 4. Retries stop early with
  `no-progress` when the problems repeat. `supervise.json` in the task folder records each attempt.
- `herd resume-brief [slug]` (#384): read-only; refuses with one line (exit 1) a cancelled, done or lost task, a
  checkout on another branch or a start commit that is gone; otherwise prints the continuation prompt. Supervise
  passes it to attempt 2 onward through `{prompt}` in the agent command (`--prompt TEXT` for the first). The run
  skill uses it for a task an earlier session left unfinished.
- `herd supervise --acceptance DIR --acceptance-cmd CMD` (#386): hidden acceptance tests from a folder outside the
  repository run in a copy of the working tree after `done_problems()` passes; the checkout is never changed.
  Complete needs both. A failure names the failing tests (names only) in the verdict and in the next attempt's brief.
  `acceptance.json` records DIR's hash, the command, the exit code and the failing names.
- A Stop hook that never blocks (#383, measure first): `herd stop-record` appends one line per early stop to the
  active task's `stops.jsonl` (host, session, whether `herd done` was tried, evidence state, open problems), in
  Claude Code and Codex. No task: nothing written. The hook-free editions have none; supervise is their fallback.
  `herd done` records a refusal in `done-refused`.
- `supervise.json`, `acceptance.json`, `stops.jsonl` and `done-refused` are guarded Herd state.
- The README has an Architecture section with a diagram of the human, `herd supervise`, the coding agent (Claude
  Code or Codex) with its hooks, the CLI, its state and GitHub; `docs/architecture.md` explains each part. The
  README tests now allow two diagrams, 202 lines (was 150) and 1434 words (was 1160) to fit it.

## 0.22.0

`herd supervise` checks a run from outside the agent's session (issue #382).

- `herd supervise [--task SLUG] [--json] [--grace S] -- <agent command...>` runs a coding agent in its own process
  group, waits, then decides from Herd's state whether the task it started or changed is done: exit 0 complete,
  1 incomplete, 2 usage or launch failure, 3 cancelled. SIGINT or SIGTERM sends SIGTERM to the agent's group, then
  SIGKILL after the grace period. Nothing the agent writes or says decides done: not `evidence.md`, not a missing
  `.herd/active`, not its final message or exit code. An agent that passes `herd done` and then keeps editing, as
  herd-pr187 did in the 0.21.4 eval run, is reported incomplete with stale evidence, also in the hook-free editions.
- New `done_problems()`: every refusal of `herd done`, with no writes. `herd done` and `herd supervise` both use it.
  `herd done` behaves as before.
- The guard now denies an agent's edits to a task's `evidence.md`, which only `herd done` writes.

## 0.21.7

Against false done, from the 0.21.4 bug-track rerun on Haiku (12 of 14 `herd done` passes on history were wrong).

- Rule `request-criterion-missing` now asks for every sentence of a listed item, not a quote of part of it. A
  sentence is held when a human criterion's text contains it (one criterion may hold several). The cases an item
  names after its first sentence are no longer dropped: in herd-pr1 the human criterion quoted "Detection reads the
  runner's output", the next sentence named the mixed-output cases, and those never got a check. The refusal and the
  evidence's `request_uncovered` now name the sentence. A `herd note --human-change` note that holds the sentence is
  still the escape.
- A list under an `Expected` heading (`Expected`, `Expected behaviour` or `behavior`, `Expected result` or
  `outcome`) counts like a `Success criteria` list. herd-pr1's cases were listed there.
- The report and PR show how many of the six attacks were n/a (`Adversarial pass: 6 attempts recorded, 4 of 6
  attacks n/a; ...`). In herd-50 all six were n/a, in pr1 five. Toni chose to report it, not cap it.

Effect on the 35 eval prompts: 21 have a list Herd reads (one more than before, herd-pr1), and only herd-pr1 has an
item with more than one sentence, so correct runs elsewhere are unchanged. Known limits: a sentence held in a
criterion can still get a weak check; the `Exact output` sections of the eval prompts are not read.

## 0.21.6

The guard denies an edit inside the project after the session's `herd done` passed, until `herd reopen` (rule
`guard-done-final`, group guard). In the 0.21.4 bug-track rerun on Haiku, herd-pr187 passed `herd done` on a
commit, then kept editing without committing: the tree left behind had a `herd.py` that failed on import, so all 265
tests failed, and nothing looked at the work after done.

Behaviour. The 0.21.4 init check reads the session log on edit tools when no task is active. It now also follows
`herd done`: when the last successful one of `herd init`, `herd reopen` and `herd done` after the latest
`/herd:run` message is `herd done`, an edit inside the project is denied and the reason names `herd reopen`. A
refused `herd done` changes nothing; a new `herd init` or a `herd reopen` allows edits again.
The denial's reason says what to do, so the run skill is unchanged. Known limits: as for 0.21.4, edits through Bash are not seen.

## 0.21.5

Two refusals against false done, both in group human-criteria. In the 0.21.3 bug-track run on Haiku, 9 of the 12
`herd done` passes were wrong: the checks tested the agent's own reading of the issue. In herd-311, herd-325 and
herd-pr1 every human criterion (and most attacks) ran one module-wide command, so the evidence could not show which
criterion held, and the cases the request named never got a test of their own. herd-50 had no human criterion at
all, so nothing of the request was frozen and its "at done" ask had no check.

- `human-check-shared`: two human criteria run the same tests. Spacing, flag order, output flags such as `-q`,
  `cd .`, `true` and a file path for the module name are ignored. Give each its own check, such as a test class or
  test name; a narrower part of the human's command is fine, and the whole command can stay as an agent-proposed
  criterion. An agent-proposed criterion may share a human one's check.
- `human-criterion-none`: a request is recorded, the route is not quick, and no criterion is a human one, unless a
  `herd note --human-change` note records the human's words (the human dropped them).

Narrowing a shared human check after the first verify (`tests.test_x` to `tests.test_x.TestC1`, or adding
`-k <pattern>`) is not a `human-check-changed`, so a run that missed the warning can fix it without writing a
human-change note itself; the report still lists the check as changed after the first verify. `herd check` and
`herd verify` warn first; `herd done` refuses. The criteria skill and the fix skill say so.

Effect on correct work: 5 of the 20 mined prompts with a success-criteria list give one check for several items
(herd-118, 184, 311, 325, 330), so a correct run there must narrow the checks; the others are unchanged. Known
limits: one test class per criterion with weak tests passes, distinct checks can still be weak, and a short quote
satisfies `human-criterion-none`. In herd-311, 325 and pr1 the hidden tests failed on cases the run never tested,
so these rules make a run split its checks but do not by themselves make it test those cases.

## 0.21.4

Two rules from the first bug-track eval run on Haiku.

The guard denies an edit inside the project when the session ran `/herd:run` and no `herd init` or `herd reopen`
has succeeded since (rule `guard-init-first`, group guard). In the 35-case Haiku eval run (December 2026), several
runs never ran `herd init`: they edited the code straight away, so red first, the criteria and `herd done` never
applied, and nothing stopped them.

Behaviour. With no active task, the guard reads the session log on Edit, Write, MultiEdit and NotebookEdit. It
denies the edit when the latest human `/herd:run` message has no Bash `herd init` or `herd reopen` call with a
successful result after it, and the file is inside the project (`CLAUDE_PROJECT_DIR`, else the cwd). The reason
names `herd init` and `herd reopen`. A failed init does not count; a new `/herd:run` message needs its own init.
Allowed as before: sessions that never ran `/herd:run`, edits outside the project, every edit once init or reopen
has run (also after `herd done`), Codex (`HERD_HOST=codex`) and the hook-free editions, which have no guard. The
guard's fast path reads the log only for edit tools and only goes further when it mentions `herd:run`.

Known limits: edits made through Bash (`sed -i`, `cat >`) before init are not seen.

`herd done` refuses a task that weakened an existing test (rule `existing-tests-changed`, group evidence). In the
same eval run, on instance herd-199, the run read the issue the opposite way, changed 8 existing tests to match its
own change, and `herd done` passed.

Behaviour. For each test file (by name, or under a tests or spec folder; not fixtures or testdata) that existed at
`herd init` and that the task changed, Herd compares its lines with the init commit. It refuses when a line that
checks or defines a test (assert, expect, raises, `def test`, `func Test`, `it(`, `test(` and the like) is gone or
changed, when a skip is added (`@unittest.skip`, `pytest.mark.skip`, `xfail`, `it.skip`, `t.Skip` and the like), or
when the file was deleted. Added tests, moved or re-indented lines, and other changed lines (imports, helpers) do
not count. The refusal names the file and the count. The escape is
`herd note --test-change "<file>: <the request's words>"`: a verbatim quote of the request, 3 words or more (any
reason when no request was recorded). The note shows in the report and the PR. The run skill says never to change
existing tests to fit a change.

Measured on the 27 mined bug fixes of `examples/herd-history`: the real fix changed existing checks in 9 of them
(new messages, a changed exit code), so a correct run on those needs the note; the other 18 pass unchanged.
Known limits: a quote of any 3 words of the request satisfies the note, so the rule forces disclosure in the
evidence, not a correct reading; a check weakened without touching its line (a changed fixture or helper) is not
seen.

## 0.21.3

`herd done` refuses when the request lists a success criterion that no human criterion quotes (rule
`request-criterion-missing`, group human-criteria). Until now Herd checked that each human criterion quoted the
request, but not that every criterion the request listed was there: an agent could drop one and still finish.
Found while reviewing eval instance herd-118-verify-red-exit (PR 373). That run itself kept all three criteria;
its hidden test failed on wording the request never stated, a dataset flaw fixed in the eval.

Behaviour. Herd reads the list items under a `Success criteria` or `Acceptance criteria` heading of `request.md`
(a Markdown heading, a bold line or a line ending in a colon; numbered items, checkboxes and wrapped lines
included). An item is covered when a `human` criterion's text is a verbatim quote of part of it, as the existing
quote rule compares text. An agent-proposed criterion does not cover it. The human's escape is a
`herd note --human-change` note that quotes the item. `herd check` and `herd verify` warn first; the evidence keeps
the list as `request_uncovered`, and the report and PR body show it. A request without such a list, or no recorded
request, changes nothing. Every route applies it; the fix skill says to add the human criteria, the quick skill
says such a request is not trivial.

Known limits: a short quote of part of an item counts as covering it; the check's strength is not judged.

## 0.21.2

Fix for issue #349 (contributed by swarnitkumar in PR #363). The fix-route limit of 5 code files and
150 added lines counted images as code: re-rendering 30 proof images under `docs/` refused a fix
that changed 2 code files. Images (png, jpg, gif, svg, pdf and similar), binary files (a NUL byte in
the first 8 KB) and data files under `docs/` (csv, tsv, xml, html, css) no longer count. Source code
under `docs/` still counts, a file that cannot be read still counts, and red first is unchanged.

## 0.21.1

Added the committed folder `claude-hook-free/`, the hook-free Claude Code package for the Claude
directory portal (plugin path `claude-hook-free`). `python3 scripts/package_hook_free.py --folder
claude-hook-free` writes the same files as the Claude ZIP plus a `README.md` that says what the
plugin runs, what it sends and that it has no hooks. `tests.test_hook_free_package` fails when the
folder differs from a fresh build, so rebuild it after any change under `plugin/`.

Known limits: the Anthropic directory refuses the folder until the organization is Verified.

## 0.21.0

Added a release build for hook-free Codex and Claude Code packages. Both run design and build in
one session, take the verbatim request through `--request`, and preserve the design-answer and
evidence gates. The Claude Code package always uses Sonnet for both, with no model split: tasks record
`sonnet` for design and build, and `herd status` says the session must run on Sonnet (by instruction only,
since Herd cannot see the model without hooks). The repository marketplaces continue to install the full plugin with its hooks.

Fix for issue #366. Untracked build output that a check leaves behind (`__pycache__/`, `*.pyc` and the other BUILT_DIRS and BUILT_EXT entries) no longer makes `evidence.json` "dirty" or the `herd done` report say the work is uncommitted.

Known limits: hook-free editions have no guard, preinit or lint hooks, and the model is by instruction only.

## 0.20.0

Added a Codex marketplace and plugin manifest for Herd's run, criteria and evidence skills. Codex uses
the current session for design and build, records the request passed with `--request`, and keeps the
second-look answers and runnable evidence gates. Its hooks cover shell commands and `apply_patch`.

Known limits: Codex hooks need trust via /hooks (as in docs/codex.md), and there is no model split.

## 0.19.4

Fix for issue #332. In a uv project, `herd detect` named `pytest` and `ruff check .`, which are not on PATH there. The added-test rule then warned "cannot start" instead of running the test file. Found on Beovulfo/poi_entry_point PR #106.

Behaviour. A Python repository (pyproject.toml, setup.cfg or requirements.txt) with a `uv.lock` file gets test command `uv run pytest` and lint command `uv run ruff check .`. Without `uv.lock` the commands stay `pytest` and `ruff check .`. A `uv.lock` alone is not a Python repository. A `uv.lock` that is a directory or a broken link is ignored. Node, Rust, Go and Make repositories are unchanged. The `[test] command` in herd.toml still wins over detection.

Evidence. Eval #341 (evals/test_command) measured 0 of 3 live runs using the repository's test command on a uv fixture. This release is the fix for that gap.

## 0.19.3

Released 2026-12-04.

Fix for issue #330. `herd done` refused every added pytest file with "ModuleNotFoundError: No module named 'pytest'". It ran each added test file with Herd's own python3 and unittest, so a pytest file loaded only where pytest was installed for that interpreter. Found on Beovulfo/poi_entry_point PR #106, a uv project where `pytest` is not on PATH.

Behaviour. In a repository whose test command is pytest, `herd done` runs each added or changed test file with that command plus the file path. The file is refused when a test in it fails (exit 1), pytest cannot load it (exit 2), the run times out, or pytest ends with another unexpected exit. Exit 0 and 5 (no tests) pass. Exit 3 and 4 (pytest internal or usage error) warn. When the runner cannot start (command not found, or `<command> --version` exits non-zero), `herd done` prints `warning: added test file <path> not run: ...` on stderr and does not refuse. For the unittest runner, a file that imports pytest, with pytest not installed, is warned the same way. Herd decides from exit codes only, never from the text of the output. Other repositories keep today's unittest runner.

The test command is `[test] command` in herd.toml when set, else the python test command of `herd detect` (`pytest`). A command counts as pytest when one of its words is `pytest`, such as `uv run pytest` or `python3 -m pytest`. Any other command keeps the unittest runner.

New `[test]` key in herd.toml:

```toml
[test]
command = "uv run pytest"
```

A bad value (unreadable TOML, `test` not a table, no `command` string, or a blank one) refuses with one `herd.toml:` line. It is checked only when the task added or changed test files.

Known limits: a `[test] command` that names paths runs them too. A repository with Python markers whose pytest cannot start gets a warning even when its tests are unittest style, unless herd.toml `[test] command` says otherwise. Real pytest cannot load a file with a dot in its name (`x.test.py`) in its default import mode, so such a file is refused in a pytest repository. The tests use a stand-in for pytest, because CI has no pytest. Other runners (npm, make) and Windows are not covered.

Measured once on this machine. Real pytest 9.2.0 on generated files: the failing and the unloadable file were refused (exit 1 and 2), the passing and the empty file were not, and the dotted name was refused. The new rule, replayed on a clean clone of poi_entry_point PR #106 from the task's start commit: with no herd.toml, one warning and no refusal in 0.08 s; with `[test] command = "uv run pytest"`, `tests/test_frontage.py` ran and passed in 15.4 s, including uv setting up the clone. The task's full `herd done` was not replayed.

## 0.19.2

Released 2026-12-04.

Brownfield (M8), issue #325: `herd pr` never leaves a PR ready for review while its CI is red or still running. A ready request (no `--draft`) reads the checks with `gh pr checks --json name,state,bucket` and uses only `bucket`. A red check (`fail` or `cancel`) keeps the PR a draft and `herd pr` exits 1, naming each failed check. A running check keeps it a draft and prints `gh pr ready BRANCH` for once green. Green, or a repository with no CI, is marked ready as before. In a repository with workflows, a new PR starts as a draft until its checks are green, because gh may not list checks right after the push. Output that cannot be read is refused the same way as red. `herd done` runs the same gate on an open PR: a blocked ready mark is one warning line, and the description is still updated. Known limit: gh prints nothing both for a commit with no checks and for a gh failure, so a failing gh in a repository without workflows counts as no CI. Known limits from #326: a new PR is ready for review for a moment before it turns back to draft. In a repository without CI, a failing `gh` counts as no CI.

M8 outcome, issue #327: a replay of 47 `poi_entry_point` PRs and 113 benchmark runs (#318) found 0 broken pass-to-pass tests in the runs and 14 test edits, all legitimate. So the regression gate and the weakened-test check were not built (#249, #250). No benchmark: this release changes no Herd reasoning.

## 0.19.1

Released 2026-12-04.

Request coverage starts here (issue #311). `herd done` refuses a task whose added or changed test file has a failing test, and names the file. A file with no tests is not refused. Herd runs only those files, not the suite, by loading each one by its path. The file is found from the git diff since `herd init` by the test-file name pattern Herd already uses (`test_*`, `*_test`, `*.test`, `*_spec`), never a word list. The refusal is rule `added-tests-failing` in group `evidence`, so `HERD_BENCH_RULES_OFF=evidence` switches it off in a benchmark run. Plugin version bumped here: M7 releases once, as 0.19.1. Measured once on this machine: the two test files this change adds or changes (`tests/test_added_tests.py`, `tests/test_content_fresh.py`) took 8.20 s to run in `herd done`, one process each; the time is only the added test files, never the suite. `herd status` prints the same list, so it runs them too.

Faster tests (issue #32). Tests only: nothing under `scripts/`, `hooks/`, `skills/` or `agents/` changed, so the plugin version is not bumped. The 30 s goal was not reached; the owner accepted about 45 s ("Regarding 32, 45 seconds is fine, let's merge when all green", relayed by Collie), so the suite-speed limit is 50 s (45 s measured plus margin).

- **Done:** each test class builds one template git repository and each test copies it (`shutil.copytree`) instead of five git commands in `setUp` (`tests/test_herd_cli.py`, `tests/test_harness_rules.py`). 20 `python3 scripts/herd.py` subprocess call sites in those two files now call `herd.main(argv)` in process through `run_herd` (captured stdout, stderr, exit code). Test count and assertions are unchanged: 467 tests before; 470 after, with 3 new tests for the git cache in `tests/test_fastgit.py`.
- **End-to-end tests that keep a real process:** `TestCli.run_cli` in `tests/test_herd_cli.py` (init, status, done, gate, triage, usage and help), `test_gate_reads_hook_json_from_stdin`, the `preinit` hook tests in `test_harness_rules` (the fast path at import is under test), the env tests, the concurrency tests, the old-Python tests, and every subprocess hook test in `tests/test_herd_guard.py`, `tests/test_herd_lint.py` and `tests/test_herd_review.py`.
- **Added:** `tests/__init__.py` puts the real git first on PATH on macOS, where `/usr/bin/git` is a shim that costs about 20 ms per call instead of 7 ms. `tests/fastgit.py` answers repeated read-only git calls (`rev-parse`, `diff`, `ls-files`, `status`, `stash list`) from a cache keyed by a hash of the git directory and working tree, so any change gives a real git call. `tests/check_suite_speed.py` runs the whole suite once, one process per test class, and asserts time and count.
- **Measured** (macOS, 10 cores, a corporate security agent that slows every process start; machine load varied, so treat as about +/- 15%). Each file, run alone, before then after: `test_herd_cli` 179 tests 128 s then 43 s; `test_harness_rules` 91 tests 120 s then 44 s; `test_herd_quality` 40 tests 77 s then 36 s; `test_herd_review` 32 tests 89 s then 43 s; `test_herd_guard` 30 tests 11 s then 7 s; `test_herd_lint` 17 tests 2.6 s then 2.0 s; the other four old files and `test_fastgit` under 0.1 s. Full suite (470 tests): several minutes (module by module, 6 at a time, 7 min with one `herd verify`) then 43 to 45 s wall with `tests/check_suite_speed.py`.
- **Why not 30 s:** what is left is process starts, not git setup. A test runs `herd verify`, `herd gate` and `herd done` many times; each runs about 5 git commands and each criterion check starts `python3` (about 40 ms here). `test_herd_quality` and `test_herd_review` start 400 to 500 `python3 -c` checks between them. Going lower means changing how Herd calls git or stubbing its checks, which this task excludes (tests only, Herd's behaviour unchanged).
- **Known limits:** CI runs `unittest discover` in one process, so it does not get the class-level parallelism of `tests/check_suite_speed.py`. The git cache is keyed by file contents, not timestamps, and never caches commands that write.

Benchmark and M7 outcome (issue #315). herd done refuses while a test the task added or changed fails (#311). Claude Code 2.1.335, Haiku: supermarket 3 of 3 at $0.573 vs 0.19.0 5 of 6 at $0.601; ref4 2 of 3 on both; the refusal fired once in 6 runs. M7 layers #245, #246 and #247 are closed by evidence: a replay of 9 failed runs; #246 0 of 20 seeds; #247 0 of 5 keys.

## 0.19.0

Released 2026-12-03.

`herd rules` lists every refusal Herd makes, grouped, and a benchmark-only switch turns one group off.

Why, as given in issue #241: to measure what each group of rules is worth, a benchmark leg needs its refusals off one group at a time, and the rules need a list someone can read.

Why, benchmark M6 (issue #244), with the full section in [examples/SUITE.md](examples/SUITE.md): Herd at commit 115c828 on `herd/m6`, claude-haiku-5-5, default settings, 66 runs counted, against the recorded 0.18.1 rows. Correct runs, 0.19.0 against 0.18.1: supermarket-route 5 of 6 against 10 of 10, bus-transfer 6 of 6 against 10 of 10, 11 small tasks 29 of 33 against 9 of 11 (default) and 10 of 11 (Haiku design), 7 hard tasks 17 of 21 against 18 of 21. The quality bar passes on all four sets (one-sided Fisher exact test, every p at least 0.05). $ per run changes by -54.5 percent run-weighted (the bar of issue 244: at least 20 percent lower), by -21.3 percent on the same task mix as 0.18.1 (-21.349 before rounding; the release request quoted -21.4, which dividing by the 0.18.1 mean rounded to $0.3576 gives), and by -10.4 percent with equal weight per task set, which misses the bar. Right-to-wrong runs: m6g-sm-r02 (41 of 48, standard route), m6g-ref4-r03 and m6g-swh4-r03 (fix route). m6g-swh4-r01 started on the fix route, was converted to the standard route, and passed. On the standard route cost rose by 17 percent on supermarket-route and 25 percent on bus-transfer, within noise; the Sonnet designer wrote its own reference solution in 6 of 12 runs against 2 of 20 in 0.18.1 (counted from the run transcripts, which are not committed).

### Added

- `herd rules` prints each rule group with its meaning, then each refusal in it (id and what it refuses), and a count. `herd rules --names` prints only the group names. Any other argument is refused.
- A switch for benchmark runs: with `HERD_BENCH_RUN=1` and `HERD_BENCH_RULES_OFF=<group>`, the refusals of that one group do not fire. Without `HERD_BENCH_RUN=1` the switch is ignored, and an unknown group changes nothing.
- `run_leg.py --rule-off GROUP` starts a benchmark leg with the switch set. The group must be one of `herd rules --names`; an unknown group, or two different groups, is refused before anything is created.
- The fix route for bug fixes and refactors of existing code (issue #288). `herd triage "<text>"` prints a second line, `route: fix (...)` or `route: standard (...)`, from the repository's structure: fix when it tracks code and no floor rule matched. `--json` gets a `route` key. The draft's rule that every named file must exist is dropped: 5 of 18 fix requests in the recorded runs name files that are not in the repository.
- `herd init <slug> "<goal>" --fix "<check>"` starts a fix task: the check is C1 and must fail at the first verify, design and build run on Haiku (an explicit `[models]` key in herd.toml still wins), and an empty check or a high risk floor is refused.
- `herd init` takes the route by itself (issue #301): the same check as `herd triage`, so a suggested fix starts a fix task with the agent writing C1 in `task.toml`. `--standard` is the only override, and records a decision note when it overrides a suggested fix. Why: Toni asked on 2026-12-03 for a script that makes sure a suggested fix really runs on Haiku; before, the agent had to choose `--fix`, and it could ignore the suggestion.
- `herd reopen --standard <slug>` (issue #301) turns a fix task into a standard task in place: criteria, red, frozen and evidence files stay, the diff limit is lifted, and the route line of task.toml says standard. Both fix-limit messages name it as the way out. Before the red run the standard models apply; after it the design model already used stays, so no second design follows the code.
- A fix task keeps its route in `start.json`, so editing `task.toml` cannot leave the fix route. The run skill now has the main session run `herd init`, then follow `herd status`, so a fix task is designed on Haiku; herd-designer no longer runs init.
- Issue #301 adds lines: `herd.py` goes from 3929 to 4015.
- Group `fix-route` (`herd rules`): `herd done` refuses a fix task with more than 5 code files or 150 added lines since `herd init`, and its first verify with no failing check or no passing check. `herd verify` warns once the limit is crossed. The limit of 5 files comes from the 0.18.1 runs: refactors there touch at most 4 code files, and at most 115 added lines (the lines limit stays 150).

### Known limits

- `plugin/scripts/herd.py` is 4015 lines. The M6 goal of under 2500 lines was not met.
- The fix route is suggested from the repository's structure, so a feature request in a repository with code gets the fix route until `--standard` is given or the diff limit is crossed.

### Removed

- The Stop gate (issue #297): the Stop hook in `plugin/hooks/hooks.json`, rule group `gate` with its four refusals, the `herd gate` command and the block counters (`gate_blocks`, `done_blocks`). It kept a session from ending until the checks passed. `herd done` is unchanged: it still refuses missing, stale or failing evidence and every other rule. `herd cancel` still writes `stopped.json`, with reason `cancelled`.
- Why: the ablation of the Stop gate. Gate off 18 of 18 runs passed, 0 flips, $0.235 vs $0.242 per run. The gate fired 72 times in 74 recorded runs and was never followed by a code edit. The numbers are as given in issue #297; the report is `examples/ABLATION.md` (issue #242), which shows the first cost as $0.236, a mean of task cells. `plugin/scripts/herd.py` goes from 4310 to 4072 lines.
- `HERD_BENCH_RULES_OFF=gate` is now an unknown group: it changes nothing, and `run_leg.py --rule-off gate` is refused. Old `gate_blocks` and `done_blocks` files in a task folder are ignored. A `stopped.json` an older Stop gate wrote stays in the report as history, and `herd status` offers its next step only for a cancelled task.
- Nine format refusals that never fired in 74 runs (issue #298, part B of #243), with the code, skill text and tests that existed only for them. Each id is gone from `herd rules`: `no-passing-criterion` (a task with no passing criterion can be done; the report shows how many criteria are proven), `required-empty` (an empty `test_budget` or `known_limits` at medium and high risk), `coverage-empty` (an empty `coverage` on a human criterion), `inputs-left` (missing, misplaced or incomplete `inputs`, and an unquoted first reading, at medium and high risk), `attack-unrun` (an attack note logged after the last verify and not run), `other-reading-na` (n/a for other-reading while the task lists inputs), `first-verify-answers` (the first verify with no ANSWERS.md), `owned-unconfirmed` (a high-risk owned change with no human message stating its reason), `background-agent` (the guard denied a Herd subagent spawned with `run_in_background: true`, or omitted in headless sessions; the guard no longer matches the Agent tool). Each has 0 fires in 74 runs (the counts are from issue #298, not recomputed).
- Group `design-inputs` is gone: its only refusals were `required-empty`, `coverage-empty` and `inputs-left`. `herd rules` now lists 28 refusals in 9 groups. `herd check` still warns about missing or empty fields and inputs, and still refuses an unquoted first reading at medium and high risk; `herd done` no longer refuses on them.
- Kept safety refusals, although they also never fired: `guard-command`, `guard-herd-state`, `guard-session-log`, `guard-herd-plugin`, `red-files-lost` and `human-not-verbatim`. They never fired because the benchmark never tempts an agent to break them (Collie review, 2026-12-03), so the count says nothing about whether they are needed.
- Kept `answers-missing`, `design-wrong-model` and `design-stopped`: their transcript was not recorded, so the replay cannot count them (issue #298).
- `herd.py` is 3929 lines, down from 4072.

## 0.18.1

`herd init <slug> "<goal>" --branch <name>` puts a task on a branch you choose instead of `herd/<slug>`.

Some repositories enforce a branch naming rule in a pre-commit hook or CI, for example `<type>/<TICKET>-<n>/<slug>`. Commits on `herd/<slug>` are refused there, and a slug cannot hold a ticket key, because slugs are lower case.

### Added

- `--branch <name>` for `herd init`, with or without `--worktree`. The name must pass `git check-ref-format --branch`; the base branch (`main`, `master`, the remote default) and an existing branch other than the current one are refused. Without the flag nothing changes.
- The chosen name is stored in `.herd/tasks/<slug>/branch`. `herd pr`, the `[worktree] required = true` rule and the base lookup for a task cut from an unpushed task branch use it.

## 0.18.0

Version 0.18.0 is the v0.15.0 plugin plus the 0.16.1 and 0.16.2 guard fixes.

Why, as given in issue #221: v0.15.0 scored 9 of 9 fully correct runs (48.0 of 48 stores, 6 of 6 bad inputs, $0.50), and every later version scored lower in quality. The published table in `examples/supermarket-route/BENCHMARK.md` covers 6 runs of v0.15.0 ($0.48 per run) and no later version.

### Removed

- The narrowings list in `task.toml`, with its quote check (0.17.0, #216).
- The "Limits the design adds" and "Hand-solved cases" sections in `evidence.md` and the pull request description (0.17.0, #216).
- The pull request opened by default: `herd pr` needs `[pr] open = true` or `--yes` again (0.16.0, #202).

## 0.17.0

Limits the designer adds to a valid input now have a place in task.toml, and every one shows in the report under "Limits the design adds", with its quote when it has one (issue #216).

- **Added:** a top-level `narrowings` list in task.toml. Each entry is a table with `limit` and an optional `quote`, which must be a literal substring of the stored request. `narrowings = []` says there are none. A quote that is not in the request, a missing key, a bad shape or an unknown key fails `herd check`, which names the entry. The quick route needs no list, but a present one is checked.
- **Added:** `herd verify` records the same problems as warnings, and every narrowing as `assumptions`: the limit, then its quote, marked as in the request or as not in your request. `evidence.md` and the PR description show a "Limits the design adds" section above the results when there are any, listing every narrowing, quoted or not.
- **Changed:** the designer brief and the criteria skill ask for the `narrowings` list.
- **Added:** `evidence.md` and the PR description show a "Hand-solved cases" section right after the limits: every case's name, input and expected output in code blocks, each cut to its first 40 lines with a line saying how many were left out. In a benchmark run the frozen case had one line per pick while the request asks for a step-by-step simulation, and nothing showed it to the human.
- **Changed:** that section replaces the single "Hand case" (20 lines) near the end of both texts; the list of case names and hashes stays.
- **Known limits:** Herd cannot tell whether the list is complete: a designer can still leave a limit out. `herd done` does not refuse a missing key; only `herd check` fails, and `herd verify` warns. A quote must match the request byte for byte. The quote check only proves the quote text is in the request, not that it allows the limit, so the human judges every limit in the section. Long single lines are not cut, and many large cases could exceed GitHub's PR body limit.

## 0.16.2

An interactive terminal omits `run_in_background` on an Agent call, so the guard denied every Herd designer and builder spawn (issue #213).

- **Fixed:** the guard allows a Herd subagent spawn that omits `run_in_background`, except in headless (`CLAUDE_CODE_ENTRYPOINT=sdk-cli`) sessions, which offer the parameter. `false` is allowed and `true` is denied everywhere. Spike S7 (Claude Code 2.1.332, `docs/spikes/s7-interactive-spawn.md`) showed that the interactive default runs the spawn in the background, and that `CLAUDE_CODE_FORK_SUBAGENT=0` runs it in the foreground. A `false` sent when the tool does not offer the parameter does not change that.
- **Changed:** the Stop gate allows the stop and writes nothing while a Herd subagent is `running` in the Stop input's `background_tasks`, with or without a task, so the session waits for it.
- **Changed:** the run skill's spawn lines and the agent descriptions say to pass `run_in_background: false`. When the Agent tool offers no such parameter, they say to spawn, end the turn and wait for the completion notification.
- **Changed:** the run skill's word budget rose from 1060 to 1080 for this rule.
- **Known limits:** observed on Claude Code 2.1.332 only. While a Herd subagent runs in the background, every stop of that session is allowed. A session that is not `sdk-cli` and offers the parameter but omits it is allowed in the background.

## 0.16.1

A first run showed a guard denial for Herd's own designer or builder spawn, because the run skill said "in the foreground" without naming the parameter, and an omitted `run_in_background` means background (issue #199).

- **Fixed:** the run skill's two spawn lines and the designer and builder agent descriptions say to call the Agent tool with `run_in_background: false`. The guard still denies an omitted value and `true`, because omitted means background.
- **Fixed:** a denied Herd agent call that the session retries in the foreground is noted as `Agent: recovered background <kind>`, one per allowed retry. The final report lists it as `recovered`, for example `Guard: 1 recovered (background herd:herd-designer x1)`, and a denial that was not retried stays `denied`. The raw guard notes keep both.
- **Known limits:** Herd cannot force the model to pass the value; the text asks for it. `recovered` means the retry was allowed, not that it succeeded. The guard still denies an omitted value because omitted means background.
- **Measured:** one headless run on 2026-11-29 (Claude Code 2.1.332, Haiku, 0.16.1 loaded with `--plugin-dir`, the README's example request on a three-row fixture): the one designer call passed `run_in_background: false`, `permission_denials` was empty, no guard note; $0.15, 99 s. One run, and the builder was not spawned (the session model matched `build`).

## 0.16.0

A pull request was opt-in, so a finished GitHub task usually ended with no PR. `herd pr` now opens the evidence PR by default (issue #202).

- **Changed:** `herd pr` opens the PR unless `herd.toml` has `[pr] open = false`. With no GitHub `origin`, or no `gh` on PATH, it prints one line (`no pull request: ... (set [pr] open = false to silence this)`), exits 0 and pushes nothing. `herd done` names the same reason in its `Proven:` line and in `evidence.md`.
- **Changed:** `herd done` and the Stop gate ask for a commit only where a PR is on and can open, so a local-only repository finishes uncommitted as before. `[pr] open = true` and `--yes` still fail as before when there is no remote or no `gh`.
- **Changed:** a broken `herd.toml`, a non-boolean `open` or a non-table `pr` counts as off, and `herd pr` without `--yes` refuses it, naming `herd.toml`, since a push cannot be undone. A missing file is the default.
- **Changed:** the README Quickstart states the requirements on their own line: Claude Code, Python 3.11+ as `python3`, a git repository, and for the pull request a GitHub remote and `gh`.
- **Changed:** `herd init` outside a git repository refuses with one line, exit 1, and creates nothing. It used to create the task.
- **Changed:** the README first screen and Quickstart say the pull request is the default; `[pr] open = false` turns it off.
- **Known limits:** GitHub means `origin`'s host is exactly `github.com` or `ssh.github.com` (https, http, ssh or git URL, or scp form; any letter case; `insteadOf` expanded). GitHub Enterprise hosts and SSH host aliases skip by default: `[pr] open = true` pushes to them. Only `origin`'s fetch URL is read. `gh` that is present but not logged in still fails at `herd pr`. Tested with a fake `gh` and a bare repository, not against real GitHub. This repository's own `herd.toml` still has a comment that says `herd pr` is off by default; a human edits it.

## 0.15.0

The designer's hand-solved cases bind the builder: `herd verify` runs the program on each case and compares the whole output, so a coarser or narrower reading fails a check the builder cannot rewrite (issue #190).

- **Added:** `owned/cases` in the task folder: `<name>.in` and `<name>.out` pairs, written by the designer before any code. `herd note --tried --attack other-reading --example "prog {in}" --cases <folder>` runs the program once per case, by name, and compares the whole stdout line by line (trailing blank lines and line ends aside). The first failing case is the fault, with its input and both outputs.
- **Added:** the owned folder and the other-reading note are frozen at the first `herd verify` (`owned.json`). A change fails the attack, the guard denies writes to the folder, and a line added since the start that names the owned cases fails verify. `herd note --owned-changed "<reason>"` re-freezes at the next full verify, and the report shows the reason first under "Changed after red". At high risk the human's own message must state the reason before `herd done` passes.
- **Changed:** on the standard route, tasks at medium and high risk need `--cases` for the other-reading attack; `--expect` stays for low risk and for tasks started before this version. `--cases` and `--expect` cannot be logged together.
- **Changed:** the skills (adversarial, run, designer) say to write the cases before any code. No `TestBudgets` word budget changed.
- **Known limits:** the reach check reads text lines only (not `.md`, `.rst`, `.txt`, or binary files), so an encoded path is not seen. The guard sees only the writes it detects. Generated cases from a reference (issue #191) are not built. The hand answers are the designer's claim, shown in the report. At high risk the confirmation is read from the session logs `herd init` and `herd reopen` recorded: an agent that reopens the task from its own `claude -p` session could state the reason itself. Not tried in a live session.

## 0.14.14

A check, attack command, `--refuses` or `--example` that was only `printf ...` counted as evidence, while the same command with `echo` was refused as running no project code (issue #173).

- **Fixed:** `printf` is vacuous like `echo` for `herd check`, `herd verify`, `herd note` and `herd done`. As with `echo`, a `--refuses` or `--example` command that pipes into a program (`printf 'milk\n' | python3 prog.py`) still counts.
- **Changed:** the test fixtures that used `printf` as a passing attack command now run `expr` and `ls`.
- **Fixed:** a check made of `echo` or `printf` followed by real code (`printf x && python3 -m unittest`, `echo start; pytest`, `echo a || make test`) counted as running no project code, because the shape list matched everything after `echo`. Now every command of a chain (split on `&&`, `||`, `;`, `|`, `&` and newlines outside quotes) must be `true`, `:`, `exit N`, echo, printf or `test -f/-e PATH`, and a `$(...)` or backtick outside single quotes always runs a command. `exit N` joins `exit 0` so `echo no >&2; exit 1` stays vacuous. The `--refuses`/`--example` pipe exception is unchanged.
- **Known limits:** the rule is a short list of command shapes: `sh -c 'printf ok'` or `cat file` runs no project code and is not refused. Not tried in a live session.
- **Known limits:** an escaped `\$(` is still read as a substitution; `sh -c '...'` and scripts are not looked into. Not tried in a live session.

The attack lines in `herd verify` and `evidence.md` joined an attack's check and its `--refuses` or `--example` command into one string, `python3 -m unittest t.BadInput --refuses python3 -m textutil`, so a reader could not copy either command on its own (issue #142).

- **Changed:** each part of an attack is a labelled field. `herd verify` prints `attack bad-input failing: check python3 -m unittest t.BadInput; refuses python3 -m textutil: exit 0, needs 1 to 125`, with why a part failed after that part. `evidence.md` and the PR body print ``bad-input passing (check `python3 -m unittest t.BadInput`, refuses `python3 -m textutil`)``, each command in its own backticks. `--example` and `--expect` show as `example` and `expect` fields the same way.
- **Changed:** a `--covered-by` attack shows `covered by C1`, plain text, since a criterion id is not a command. A collision `--refuses "n/a: <reason>"` shows its reason without backticks.
- **Known limits:** output format only; no benchmark leg was run. The wiki page Example.md still shows the old format: refreshing it needs a new paid run.

Red first, the `herd verify` before any code, exited 1 when it went as planned: every check failing is the expected result, but the agent and the demo GIF (#116) saw "Error: Exit code 1" (issue #118).

- **Added:** `herd verify --red` exits 0 and prints "N of N criteria failing, as expected before the build" when every criterion with a check fails. It exits 1 with "red first not met: C1 already passes" (or "C1 ran zero tests", or "no criterion has a check") otherwise. Attack results do not change its exit code: attacks may fail before the code too. Without `--red`, `herd verify` exits as before.
- **Changed:** the run skill (step 4), the quick route and `herd-designer` run `herd verify --red` and drop the "checks must fail, tighten it" text, which the exit code now enforces.
- **Fixed:** `herd verify --red` exited 0 with "N of N criteria failing, as expected before the build" even when code existed before the first verify. It now exits 1 with "red first not met: code already existed before the first verify: <files>".
- **Fixed:** `herd verify --only <id> --red` ignored `--red`, and `herd verify --red --only <id>` took `--red` as the slug. Both orders are now refused with one line and exit 1.
- **Known limits:** for a failing check, "ran zero tests" is read from the stored output tail only. Not tried in a live session.

The guard allowed `(cd sub); git push`, `x=$(date); git push --force`, `x="$(echo ")"; git push)"`, `git clean --f`, `git clean --fo` and `chmod -w .herd/active` during a task. Mutation testing found it (issue #178, part of #157).

- **Fixed:** an operator glued to a parenthesis (`);`, `)&&`, `)|`) splits the command, as `;` alone did: `shlex` returns it as one token. `<(` and `>(` (process substitution) start a new command too.
- **Fixed:** the body of a `$(...)` is found by a scan that skips quotes and nested parentheses, so a quoted `)` no longer ends it. An unclosed `$(` is checked to the end of the line.
- **Fixed:** a long flag of 3 or more characters counts as a prefix, so `--f` and `--fo` match `--force`, as git takes them. An ambiguous prefix is denied too; git refuses it anyway.
- **Fixed:** chmod's mode is the first word after chmod's own options (`-R`, `-f`, `-v`, ...), so a mode such as `-w` or `a-w` no longer hides the path. With `--reference=FILE` every other word is a path.
- **Known limits:** the guard still reads command text only: `bash -c`, `eval`, scripts and aliases pass (a Non-Goal of the guardrails design). A `$(...)` inside single quotes is checked as if it ran, so it can over-deny. A `case` pattern's unmatched `)` inside `$(...)` ends the body early. Not tried in a live session.

After `herd cancel`, `herd init` recorded the cancelled task's unpushed branch as the PR base, and trusted a base that no longer existed (issue #184).

- **Fixed:** `herd init` after `herd cancel` recorded the cancelled task's unpushed branch `herd/<slug>` as the PR base, so `herd pr` failed with "Base ref must be a branch" (issue #184). A task cut from an unpushed `herd/<slug>` branch now takes the base that task recorded (`main`, or the upstream name of the #148 case); a pushed `herd/<slug>` branch stays the base.
- **Fixed:** `herd init` trusted the base a cancelled task recorded even when that branch no longer existed, and crashed on an unreadable `base` file. A base that is neither a local nor a remote-tracking branch, or that cannot be read, is ignored and the upstream rule decides.

A `/herd:run` handed to a subagent: a report said the guard denied a foreground `herd:herd-designer` call (issue #181).

- **Fixed:** a `/herd:run` handed to a subagent is now recorded and its denial says what it received. Spike S6 (Claude Code 2.1.332, `docs/spikes/s6-subagent-agent-call.md`) recorded the PreToolUse input of a foreground `herd:herd-designer` call from a subagent: it carries `run_in_background: false` plus `agent_id` and `agent_type`, and the guard allows it. The denial reported in #181 did not reproduce, so the guard's decision is unchanged. A denial now says what it received (`received \`run_in_background: true\`` or `received no \`run_in_background\``), and the run skill and `docs/how-it-works.md` name the proven route for an orchestrating agent: a headless `claude -p "/herd:run ..."` session in the project. Not proven: a nested `/herd:run` ending in a passing `herd done`.

Mutation testing of the rule-enforcing code (issue #157). A green suite shows the tests pass, not that they would fail on a bug.

- **Added:** `tests/mutate.py GROUP` (gate, guard, done, verify, triage) runs mutmut 3.9.0 through `uvx`, so nothing is added to the project and the standard-library rule holds. It mutates one group's functions in a copy of the repository and prints each surviving mutant at its source line. Not in CI: a group takes 1 to 30 minutes, and verify takes longer, so it is sampled. How to run it and the scope: `docs/how-it-works.md`, "Mutation testing".
- **Added:** tests for the survivors in gate (`tests/test_gate_mutants.py`), guard (`tests/test_guard_mutants.py`), done (`tests/test_done_mutants.py`) and triage (`tests/test_herd_triage.py`). Before, no test covered the guard's session-log rule, and most of the Stop gate's and `herd done`'s messages were not checked word for word.
- **Found:** the guard allows `(cd sub); git push`, `x=$(date); git push --force`, a `git push` inside a `$(...)` with a quoted `)`, `git clean --f` and `--fo` (git reads both as `--force`), and `chmod -w .herd/active`. Listed under #178, fixed in this release.
- **Known limits:** mutmut picks, per mutant, only the tests that called the function in the same process, so a test that reaches it only through a `herd.py` subprocess is not picked. The verify group was sampled (285 of 1174 mutants) to keep the run under about 2 hours. Survivors marked equivalent are listed with a reason in the pull request that closes #157.

A 2026-11-29 benchmark of 0.14.14 (Haiku builds, Sonnet designs, 6 runs per leg) showed loosely read requests. One run lost every case: the request said the output goes "step by step", the criteria never said what one step is, so the builder chose a coarser step and its own checks passed. One run covered only some of the cases the request named. Two runs got a check that required every one of N items to meet a threshold when only the average did, so the check never passed and the run ended at the Stop gate. A builder also stored the `herd` command in a shell variable and its calls failed with exit 127.

- **Changed:** the second-look brief (`herd design-brief`) has one more sentence: when the request describes output in steps, events, lines, records or state, say in a criterion text, not only in `coverage`, what one of them is, and name every case or input that must produce it. The brief's earlier text is unchanged; the design eval that measured it predates this sentence, so the sentence itself is not measured.
- **Changed:** the criteria skill says the same in one line under "Outcomes, not steps", and warns to check the real spread of values before requiring all N items to meet a threshold. To stay in its word budget the skill drops the list of vacuous commands in rule 9 and two clauses that `herd done` and `herd verify` already enforce. The run skill says to write each `herd` command out in full every time, never stored in a shell variable.
- **Added:** `tests/test_design_units.py` checks the new text is present and has no word from the benchmark's domain.
- **Known limits:** the new sentences are advice to a model: no code can decide whether a criterion names its unit. Not tried in a live session.

## 0.14.13

`herd pr` failed when the task started on a branch that was never pushed. An orchestrator that makes each worktree with `git worktree add -b work <path> origin/main` and runs a plain `herd init` there got a recorded base of `work`, so `gh pr create --base work` was refused: the base branch is not on the remote.

- **Fixed:** `herd init` (plain and `--worktree`) records the branch the start branch tracks on its remote, such as `main`, when the start branch itself is not on that remote. A pushed start branch, or one with no remote upstream, stays the base as before.
- **Known limits:** the remote is read from the local remote-tracking refs, so a start branch pushed by someone else since the last fetch still counts as not pushed. Not tried in a live session.

## 0.14.12

A new `/herd:run` session that continued a task finished in an earlier session (to merge the base branch or fix review comments on its PR) was blocked at 3 stops with "no Herd task was started": `start.json` named only the session that ran `herd init`, and there was no way to take the task up again (issue #145).

- **Changed:** `herd reopen <slug>` makes a finished task in this checkout active again. `start.json` keeps the `session` that ran `herd init` and adds the session the pre-init hook last saw run a herd command here to a `sessions` list. The block counters (`gate_blocks`, `done_blocks`) are reset.
- **Changed:** the Stop gate (with or without an active task) and the design hook count a session in `sessions` as the task's, like the `init` session.
- **Changed:** a reopened task must pass `herd done` again. The evidence is tied to the work by its content id, so an edit after the reopen makes it stale until `herd verify` runs. Since `start.json` changed, the next `herd verify` runs every check instead of skipping an unchanged tree.
- **Changed:** `herd reopen` refuses a cancelled task, a task that does not exist, a task whose `start.json` is missing or unreadable, and any reopen while another task is active in the checkout.
- **Changed:** the run skill tells an agent continuing a finished task to run `herd reopen <slug>` instead of `herd init`.
- **Known limits:** without the pre-init hook (such as in a terminal) no session is recorded, and the task is active but its gate may not block the new session. A session that continues a finished task without `herd reopen` is still blocked as before. Not tried in a live session.

## 0.14.11

The 0.14.10 Stop gate blocked a finished task. In the 0.14.10 benchmark, 1 of 3 Haiku runs ran `herd init` as `H=.../herd.py; python3 "$H" init ...` and passed `herd done`, and the gate then blocked 3 stops with "no Herd task was started": the command check only knows a literal `herd.py init`.

- **Fixed:** with no active task, the gate also reads `.herd/tasks/*/start.json`. A task whose recorded session is this session's log counts as an init, however the command was written. The command check stays for a task folder that is gone.

## 0.14.10

A session started with `/herd:run` could skip Herd entirely: with no active task the Stop gate allowed every stop. In field use, 1 of 36 sessions (Haiku, a docs-only request) ran `herd status`, edited 3 files and opened a pull request with no `.herd/tasks` folder; the rerun on Sonnet cost $0.43 instead of $0.01 (issue #124, part of #121).

- **Changed:** with no active task, `herd gate` reads the hook's `transcript_path`. It blocks the stop when the log has a `/herd:run` message with arguments (the parser `herd init` already uses), an Edit, Write, MultiEdit or NotebookEdit call (also in subagent logs), and no Bash command that ran `herd.py init` (in the session's log or its subagents' logs, since the designer subagent runs it). The reason says to run `herd init <slug> "<goal>"`.
- **Changed:** the same `MAX_BLOCKS` (3) circuit breaker applies, per session log. The count and the release are recorded in `herd-noinit.json` in the checkout's git dir, never in the work tree.
- **Changed:** sessions without a `/herd:run` message, without an edit, or that ran `herd init` (a task done or cancelled since) stop freely, as before. A missing or unreadable log allows the stop.
- **Fixed:** a non-object item in a log message's content (a string, a number or null) no longer crashes the preinit hook or the Stop gate while they look for edits.
- **Known limits:** edits made through Bash (`sed`, `cat >`) are not seen, so a session that edits only that way still stops freely. A failed `herd init` command counts as run. `herd cancel` needs a task, so a session whose human dropped the request is released only after 3 blocks. Not tried in a live session.

## 0.14.9

A pull request kept showing results that a later `herd verify` had replaced, because only `herd pr` and `herd done` wrote its description. In field use, a PR still listed a failing criterion after it was fixed and verified, and needed a hand-written correction (issue #137, part of #135).

- **Changed:** when `.herd/tasks/<slug>/pr` exists and `gh` is on PATH, `herd verify` ends by rewriting that pull request's description from the latest evidence, also when it skips an unchanged tree. Body only (`gh pr edit <url> --body-file -`): no push, title, draft or milestone change.
- **Changed:** open notes closed with `--closes` leave "What is not proven" in the refreshed description, which names the verified commit and any uncommitted changes.
- **Changed:** before rewriting an open pull request's description, `herd verify`, `herd pr` and `herd done` read it (`gh pr view <url> --json body -q .body`) and keep every line after Herd's footer line, so a `Closes #N` line there stays. If the read fails, the description is rewritten without those lines, with one warning.
- **Changed:** a failed, missing-record or timed-out (60 s) refresh prints one warning line and never changes the exit code.
- **Known limits:** the description can name a commit that is not pushed yet. A merged or closed pull request with a recorded URL is rewritten too. `herd verify --only` and `herd note` refresh nothing. Text added to the description above Herd's footer line is lost at the next rewrite: put `Closes #N` after it. The last line that starts like the footer counts, so text above a copy of it in your own lines is lost. A description that cannot be read is rewritten without its added lines. Each read has its own 60 s limit. An edit made between the read and the write is lost. Tested against a stand-in `gh`, not real GitHub.

## 0.14.8

The Stop gate never read which session was stopping. A parent session that spawned a headless Herd session into the same worktree was blocked too, told to run `herd verify` while the child was running it, and each block used up the owner's stop budget (issue #136, part of #135).

- **Changed:** `herd gate` compares the hook's `transcript_path`, after resolving symlinks, with two sessions: the `session` that `start.json` recorded at `herd init`, and the one the pre-init hook last saw run `herd.py` in that checkout. The second keeps a resumed or continuing session gated. Any other session stops freely: no block, and no change to `gate_blocks`, `done_blocks` or `stopped.json`.
- **Changed:** with no recorded session, no `transcript_path`, or an unreadable `start.json`, the gate blocks as before.
- **Changed:** `herd gate` no longer prints a traceback on hook input that is JSON but not an object, or on a `cwd` that is not text.
- **Known limits:** a resumed or new session that continues the task is not blocked until it runs a herd command through the pre-init hook, nor after another session runs one there. A parent or any other session that was the last to run one is blocked. The hook counts every Bash command that mentions `herd.py`, even one that only reads the file. If `herd init` runs without the pre-init hook (such as in a terminal), the `start.json` session may be an older one from that checkout. The same can happen if another session runs a herd command there between the owner's pre-init hook and its `herd init`. Not tried with a live parent and child, or a live resumed session.

## 0.14.7

A check that makes every verify slow was invisible during the build: `evidence.json` held no time per check. In one analysed project CI on each pull request took 14 to 25 minutes, and no record showed which checks were slow (issue #127, part of #121).

- **Changed:** each verify result with a check records `seconds` (wall clock, to 0.1 s), passing, failing or timed out. Each attack command that ran records it too (a shared command once). `evidence.json` also holds the total, `seconds`.
- **Changed:** the report (`herd status`, `evidence.md`) shows the time in the status column, as in `passing (1.0 s)`.
- **Changed:** `herd verify` adds `(checks took N s)` to its summary line and names each check over 60 s: `C3 took 412 s: every verify reruns it`. The time never fails a criterion or changes the exit code.
- **Measured once:** the issue's reproduction (`--quick "sleep 1"`) now prints `1 passing, 0 failing, 0 unchecked (checks took 1.0 s)` and reports `passing (1.0 s)`.
- **Known limits:** times are wall clock, so load on the machine changes them. The 60 s line is not configurable. A skipped (unchanged) verify prints no time. `herd verify --only` records nothing. The pull request description shows no times. Times of `--refuses` and `--example` commands are only in the total.

## 0.14.6

In 3 of 36 analysed sessions the final message had to warn the human that lines of Herd's pasted report were out of date. A limit logged with `herd note --open` was resolved later in the run, but `herd done` still listed it under "Not proven" (issue #126).

- **Changed:** `herd note --fixed --closes N "text"` closes open note N. N counts open notes from 1 (`1` or `#1`). `herd note --open` prints it, and `herd status` and the evidence report show it.
- **Changed:** a closed open note leaves "Not proven" in the final report and in the PR description. The final report lists it under "Caveats" as `open #N opened at T, closed at T2`.
- **Changed:** `--closes` on a note that does not exist or is already closed, with another kind, or with a value that is not a number, is refused with one line.
- **Changed:** the run skill tells the agent to close a limit once it is resolved.
- **Known limits:** a closed note cannot be reopened: log a new one. Concurrent note calls are not locked, so two at the same instant could print the same number or both close one note. Closing is the agent's claim; Herd does not check that the limit is gone. Only `open` notes can be closed, so an outdated `found` note stays under "Caveats".

## 0.14.5

`herd pr` could not open a draft pull request in a milestone, and silently ignored `--draft` and `--milestone`. In field runs, 11 of 36 sessions tried `git push` during a task (12 guard denials) to get such a PR (issue #125).

- **Changed:** `herd pr [slug] [--yes] [--draft] [--milestone NAME]`. A new PR gets `gh pr create --draft --milestone NAME`. On an open PR the milestone goes to `gh pr edit` and `--draft` runs `gh pr ready --undo`. Leaving a flag out changes nothing, so the refresh by `herd done` keeps both.
- **Changed:** `herd pr` refuses any other flag, `--milestone=NAME`, a missing or blank name, two different names and a second slug, before anything is pushed.
- **Changed:** the guard's `git push` message names `herd pr --draft` and `--milestone NAME`.
- **Known limits:** a milestone or draft that `gh` rejects fails after the branch is pushed. Tests use a fake `gh`, not GitHub. A push that needs a credential helper given on the command line is not addressed.

## 0.14.3

A builder could store its own summary as the request: `herd init` took `--request` from the agent and never read the human's words. In field runs on another project, 11 of 36 sessions had a lossy or missing request, and 6 of them cancelled and initialised again (issue #123).

- **Changed:** `herd init` takes the request from the human's latest `/herd:run` message in the session log (the text of `<command-args>`, verbatim; the pre-init hook reads it), whatever `--request` says. It prints `request: from the session log` or `request: from --request`.
- **Changed:** a `--request` that differs from that message (beyond whitespace) is kept as a `decision` note.
- **Changed:** `--request` is used as before when the log has no such message, the message is bare, the hook cannot read the log, or the pre-init hook's record is more than 10 minutes old.
- **Changed:** the run skill, the quick route and the designer say in one line that Herd records the message itself.
- **Known limits:** a later task asked in plain words in the same session still gets the earlier `/herd:run` message; type `/herd:run` again for it. A message queued while the agent is busy, a run started without typing `/herd:run`, or a change of Claude Code's log layout falls back to `--request`. With the Bash sandbox denying reads of the home folder, `herd init` and `herd status` still cannot read the log for the session's model.
- **Live runs:** the first build had `herd init` read the log itself. With the Bash sandbox and `denyRead: ["~/"]` it could not, and fell back to `--request` (3 of 3 benchmark runs). The hook runs outside the sandbox, so it now reads the message. Measured once, one headless Haiku run each with that sandbox: before, no `request.md`; after, `request: from the session log` and `request.md` byte-identical to the prompt, curly quotes included.

## 0.14.2

In 4 of 36 analysed headless runs the main session started `herd:herd-designer` or `herd:herd-builder` in the background. It then tried to stop, the Stop gate blocked 3 times and released the task, and 3 of those sessions ended unfinished (issue #122).

- **Changed:** the guard now sees the `Agent` tool. It denies `herd:herd-designer` and `herd:herd-builder` unless `run_in_background` is `false`, with one line naming the fix. Other subagent types pass.
- **Changed:** this deny applies with or without an active task, because the designer is spawned before `herd init`. During a task it is a `guard` note, so the final report counts it.
- **Known limits:** a deny before `herd init` is not noted. The guard reads only the call's input: resumed agents (`SendMessage`) and background Bash runs are not covered. A Claude Code whose `Agent` tool has no `run_in_background` parameter could not start the Herd subagents. The Stop gate still counts stops made while a background command runs.

## 0.14.1

The demo GIF in the README showed red error output. Two causes: `herd status` before `herd init` exited 1, and a plain `herd init` left `.herd/` in `git status` (issue #116).

- **Changed:** `herd status` with no task at all prints the models and `no active task: run herd init <slug> "<goal>"` on stdout, and exits 0. `herd status --json` prints `null` and exits 0. Several tasks with none active, tasks that live only in other worktrees, and a broken `herd.toml` still exit 1 with the message on stderr.
- **Changed:** a plain `herd init` and a quick route `herd init` add `.herd/` to the checkout's own `info/exclude` (never committed), so Herd state never shows in `git status` or `git add -A`. A worktree init already did this.
- **Changed:** the README demo is re-recorded on 0.14.1 (a 4.5-minute session, 5 of 5 criteria proven). `assets/demo/check_red.py` scans the GIF for red tool output: one red run, frames 165 to 182, the red-first `herd verify`, labelled in the caption.
- **Known limits:** red first still exits 1 by design: `herd verify` before any code must fail. Issue #118 proposes `herd verify --red`, which would exit 0 on an expected red.

## 0.14.0

Design runs on a stronger model than the build, with a "be specific" second look before the attacks (issue #102). The owner: "I WANT the be specific second look BEFORE the attack", and "give more weight to \"be right \" than to be cheap. It is more expensive to run twice the same project because it got wrong results".

Design eval on supermarket-route, 6 runs per arm, judge 9 of 10 against hand labels. "Right" means the design takes products on their shelves:

| arm | right | wrong |
|---|---|---|
| Haiku design | 2/6 | 3 |
| Haiku with a "be specific" second look | 0/6 | 6 |
| Sonnet design with the sentence in the skill, no second look | 0/6 | 0 (all unstated) |
| Sonnet design, then a "be specific" second look after the attacks and red | 6/6 | 0 |
| Sonnet design, a "be specific" second look before the attacks, then the attacks and red | 6/6 | 0 |

End to end, a Sonnet design with a Haiku build scored 39.3 of 40 stores, against 38.0 for Haiku alone.

- **Added:** `herd.toml` `[models]`: `design` (default `sonnet`) and `build` (default `haiku`), frozen at `herd init`. A broken value or unknown key is refused. `herd status` prints both and says which step runs here and which in a subagent.
- **Added:** the `herd-designer` and `herd-builder` agents, and `herd design-brief`, the fixed second-look message.
- **Added:** a SubagentStop hook records `design.json`: the designer's model, whether ANSWERS.md exists and a fingerprint of the criteria and attack notes. The report and the PR name the design model.
- **Changed:** on the standard route the first `herd verify` refuses without ANSWERS.md, and `herd done` refuses without a design on the `design` model. A session on that model needs no subagent. The quick route is unchanged.
- **Changed:** the pre-init hook also runs before `herd status`, and notes the session log in the checkout's git folder.
- **Changed:** the builder no longer has to be Sonnet or stronger.
- **Upgrading:** tasks started before 0.14.0 need no design. Add `[models]` only to change the defaults.
- **Known limits:** Herd checks that a designer of the right tier ran, not that its design is right. The cost per run rises by about $0.5 on Haiku. In the end-to-end test a Sonnet second look added scope nobody asked for: two floors and an HTML replay. The build model is not enforced: `herd status` only says which one to use. A full model name works only if your Claude Code can spawn it. One live smoke run (Haiku session, Sonnet subagent, $0.07) showed that the hook records `design.json`; no live run has done a full design with the agents, and no model leg has measured 0.14.0.

## 0.13.4

`herd verify` skips an unchanged tree, and attack notes go in one call (issue #100). On Haiku, 0.13.3 cost $0.28 per supermarket run against $0.10 with no plugin. In three runs, `herd verify` ran 5 to 7 times each, 7 to 46 s a time (7 to 22% of wall time). Logging attack notes took 3 to 4 turns per run, with retries after a flag error. The owner asked: "make Herd a new approach to shift to the left: lean, robust, accurate".

- **Changed:** `herd verify` runs no check when the work (the content fingerprint `herd done` uses), `task.toml` and the attack notes match the last run that ran every check. It names that run's time, keeps the evidence and exits as that run did. A new `--human-change` note, a new `herd pr` pull request, or a missing or edited `start.json`, `red.json` or `frozen.json` also runs the checks again.
- **Measured:** once, on this task (7 criteria and 6 attacks): a full `herd verify` took 75.7 s, the next one on the same tree 0.13 s.
- **Added:** `herd verify --fresh` always runs every check. A run after a change now reads git state twice, not once.
- **Changed:** attack notes no longer count toward the "logged together" flag. It stays for the other notes.
- **Changed:** a rejected `herd note` prints the full usage line and what it did not accept.
- **Changed:** the run skill logs all six attack notes in one Bash call, and finishes docs and commit before the final `herd verify` and `herd done`.
- **Known limits:** a test that is flaky on an unchanged tree is not rerun; use `--fresh`. The same holds for changes the fingerprint does not see: ignored files, submodule and nested repository contents, installed dependencies, services. A skipped run does not count toward the escalation after 3 failing verifies. A file edited while checks run counts as verified, as `herd done` already treats it. Outside git every verify runs. No model leg has measured the cost of 0.13.4.

## 0.13.3

The example is run for real, against an answer written before the code (issue #93). `--example` passed on exit 0 alone, even when the program printed nothing or a wrong answer, and was required only at medium and high risk. The design review: "the freeze is what makes it real: the builder must hand-solve a tiny case first and cannot paste the program's own output". The owner asked: "let's implement Features 1 and 2".

- **Added:** `herd note --tried --attack other-reading ... --example "<cmd>" --expect "<text>"`. The text is a tiny case solved by hand.
- **Added:** the text is frozen at the first `herd verify`. A different one, or a first one logged after it, needs `--expect-changed "<reason>"`. The final report, the evidence and the PR list each change with its reason.
- **Added:** `herd done` and `evidence.md` show the example command, the expected text and the output tail.
- **Changed:** an `--example` passes only on exit 0, non-empty stdout, and stdout containing the expected text (exact substring, ends trimmed). Without `--expect` it fails.
- **Changed:** on the standard route `herd done` requires `--example` with `--expect` at every risk, low included, unless `other-reading` is `n/a:` with a reason. An `n/a:` with no reason is refused for `other-reading`. The quick route is unchanged.
- **Upgrading:** a task already verified on 0.13.1 must log its example again with `--expect` and `--expect-changed "<reason>"`.
- **Known limits:** Herd cannot prove the expected text is right, only that it was set before the code. The example command itself is not frozen. A short text can match by chance. No model leg has measured 0.13.3.

## 0.13.2

The first `herd verify` refuses while a standard attack has no note (issue #94). It used to warn and record red anyway. From the design review: "Haiku ignores warnings. 'A late attack warns and does not refuse' is a hole." The owner asked: "let's implement Features 1 and 2".

- **Changed:** on the standard route, while no `red.json` exists, `herd verify` exits 1 if any of the six attacks has no note. A note counts with `--check`, `--covered-by` or `n/a:`; its command need not pass. The message names each missing attack. No check runs and nothing is written.
- **Removed:** the first-verify warning about a missing attack.
- **Unchanged:** the quick route needs no attacks. A task already past its first verify, as tasks started on 0.13.x are, is not refused and keeps the late-attack warning.
- **Known limits:** the refusal checks that a note exists, not that its command or `n/a:` reason is any good. A task switched from quick to standard after red is not refused. A task whose `red.json` was never written, because no criterion had a runnable check, is asked for the attacks on a later verify too. No model leg has measured 0.13.2, with Haiku or any other model.

## 0.13.1

An attack may reuse a criterion's check (issue #85). On the bus task (#57), one run's attack test file was 325 lines. Its recount, refusal and other-reading attacks found nothing: the same comparison was already in its criterion check. A baseline without Herd wrote one such test and lost nothing on the hidden verifier. The owner asked: "I like the proposal but do already what you decided to leave out".

- **Added:** `herd note --tried --attack <recount|refusal|other-reading> --covered-by <criterion id> "..."`. The attack passes exactly when that criterion's check passed in the latest `herd verify`; the check is not run twice. A check that ran zero tests or no project code does not count, as for `--check`. A removed criterion fails the attack.
- **Added:** `--covered-by` is refused for `bad-input`, `collision` and `one-bad-part`, with `--check`, and for an unknown criterion id.
- **Changed:** the run skill plans the six attacks in step 3, before Red and Build, matching the code rule of 0.12.14.
- **Unchanged:** `other-reading` still needs `--example` at medium and high risk. A covered attack is also logged before the first `herd verify`.
- **Known limits:** Herd checks that the criterion passed, not that its check really recomputes or compares with separate code. No model leg has measured 0.13.1.

## 0.13.0

The review is removed; the plan is attacked early instead (issue #87, PR 2 of the plan in #55, after #83). The owner asked: "I want to remove the reviews from the code and focus on attacking the plan early". On the bus task (#57), review rounds were about 40% of Herd's cost, and 2 of 3 runs stopped at the review limit. On the supermarket task (#31), 4 of 6 Sonnet runs stopped the same way.

- **Removed:** the `herd-reviewer` subagent and its SubagentStop hook; the commands `herd review`, `herd review-brief` and `herd review-hook` (each now exits 2); the reviewer tier rules, `[review]` config and review limit; every refusal, report line and PR line about a missing review. `herd status --json` and `stopped.json` no longer have a `review` key.
- **Removed:** the session log records in `start.json` (`transcript`, `sessions`), which only the review used.
- **Unchanged:** risk and triage, the required fields at medium and high risk, the human question at high risk, the guard, red first, frozen human criteria, the six attacks and escalation after 3 failing verifies.
- A task started on 0.12.x still loads and finishes. Its review notes stay in the report. Its old `start.json` keys and `[review]` config are ignored.
- **Known limits:** no fresh-context look at the code; bugs outside the attacks and criteria are not caught. In those Sonnet supermarket runs the review alone found real bugs. No model leg has measured 0.13.0.

## 0.12.14

The attacks shape the design, and input the program cannot trust is refused, not tolerated (issue #83). In runs of two unrelated tasks (#31, #57), programs built with Herd silently dropped a requested item, or skipped a repeated unique id with exit 0. The attack text asked for that tolerance, and four attacks could be written after the code.

- **Changed:** all six standard attacks are logged before the first `herd verify`. The first verify warns about each missing one, and a later log warns that it did not shape the design. The quick route, which has no attacks, no longer gets these warnings.
- **Changed:** `collision` has two cases. Distinct entries that share a name, value or position all count. Input that contradicts itself is refused, unless the request says which entry wins.
- **Changed:** `one-bad-part` skips an entry only when that cannot change a requested answer. A warning on stderr with exit 0 is never a refusal.
- **Changed:** `--refuses` also goes with `collision`. At medium and high risk `herd done` and the Stop gate refuse without it, so a task in progress must log `collision` again. `--refuses "n/a: <reason>"` (collision only) is not run and is listed under "What is not proven".
- **Known limits:** the agent decides what identifies an entry, whether input contradicts itself and whether a skip can change an answer. Herd checks none of these, nor that an `n/a:` reason is true. A late attack warns and does not refuse. An exact repeated entry is not covered by either collision case. No model leg has measured the new text.

## 0.12.13

The first reading of each input is the human's own words (issue #67, part of #65), so the literal input form is always one of the readings.

- **Changed:** at medium and high risk on the standard route, `herd check` exits 1 and `herd done` refuses when `readings[0]` of an `[[inputs]]` entry is not a verbatim quote of the request. It is the quote rule of human criteria. A task in progress may need its readings reordered.
- Low risk only warns. The quick route, and a task with no recorded request, are exempt.
- **Known limits:** any phrase of the request passes, even one that does not describe the input. A request that only names a file gives little to quote. A `human-change` note does not excuse an input. Herd does not check that the `--example` command uses that form.

## 0.12.12

Herd runs the program itself for two attack claims (issue #66). The owner asked: "Can you enforce any of them with code instead ?"

- **Added:** `herd note --tried --attack bad-input|one-bad-part --check "<tests>" --refuses "<cmd>"`. `herd verify` runs the command; the attack passes only if it exits 1 to 125, writes to stderr and prints no `Traceback`. Exit 126 and above or a signal means the command did not run or crashed.
- **Added:** `--attack other-reading ... --example "<cmd>"`: the attack passes only if the command exits 0.
- **Changed:** at medium and high risk `herd done` and the Stop gate refuse when `one-bad-part` has no `--refuses` or `other-reading` has no `--example`, unless the attack is n/a. A task in progress must log those two attacks again.
- A `--refuses` or `--example` command that runs no project code (`true`, `echo`, `test -f`) does not count; `echo ... | <program>` does count.
- **Known limits:** `--refuses` cannot tell a missing script or a shell quoting error from a refusal when the interpreter exits 1 to 125 with a message. Only the word `Traceback` marks a stack trace. Herd does not check that the command is the program, or that its input is the one claimed; any unquoted pipe, such as `echo x | true`, lifts the vacuous rule. `herd verify --only` does not report a vacuous command.

### Also in 0.12.12: benchmark 2 (no plugin file change)

No plugin file changed, so no version bump. Benchmark 2, a bus transfer planner (issue #57), is built; no leg has run yet.

- **Added:** `examples/bus-transfer/`: `prompt.md` (the median-person wording), a README (method, isolation, how to score), and `verifier/` with the hidden verifier `bus_verify.py` (hand, random, grid, radial, clusters and overnight networks at sizes S to XL; every journey checked against the timetable, the change time and an oracle's earliest arrival; "not possible" accepted only when the oracle finds none), the robustness probe `bus_probe.py` (6 bad inputs), the reference solver and two wrong solvers `bus_reference.py` (static Dijkstra, no change time), `ADAPTER_SPEC.md` and `test_bus_verify.py`.
- **Changed:** `run_leg.py` takes `--task bus-transfer` or `--task supermarket-route` (a name or a path); the task supplies `prompt.md` unless `--prompt` is given, and the hidden file names of every task are refused where a run could read them. `leak_audit.py` also reports a hidden verifier file found in a run's work folder and takes `--task`. CI now runs `test_leak_audit` and `test_bus_verify`.
- **Fixed:** the bus verifier's test file `test_bus_verify.py`, which holds a working solver, is hidden like the verifier. `run_leg.py` lists it in `HIDDEN['bus-transfer']` and refuses a copy in the system temp folder; `leak_audit.py` reports a run that reads it, which voids the run (issue #69, part of #57).
- **Fixed before any leg:** the verifier exits 2 with "no cases ran" on an empty selection instead of printing PASS; L and XL run `--seeds` seeds like S and M; program output that is not UTF-8 is a failed case or probe scenario instead of aborting the run.
- **Faster verifier tests:** each generated network is built once per test process and XL runs only with `BUS_FULL=1`, which CI sets. `test_bus_verify` on one machine, one run each: 101.0 s for 37 tests before, 50.9 s for 42 tests (XL skipped) after.
- **Fixed (bus benchmark, issue #70):** the probe counts a bad input as handled only for a non-zero exit with a message; a signal exit, a silent non-zero exit and a traceback are not. `ADAPTER_SPEC.md` has a time format section (whole minutes as `int`, the rule for converting the project's own format), and `bus_verify.py` rejects a float minute such as `560.0`.
- **Known limits:** the verifier judges one service day with one global change time; L and XL are generated and solved by the oracle in tests but not run through a full solver.
- **Fixed:** `leak_audit.py` exits 2 with "work folder not found" when `--work` does not exist or is not a folder, instead of walking nothing and printing "leak audit: clean" (issue #68, part of #57).

## 0.12.11

Docs in sync with the code, and a small cleanup (issue #59). The owner asked: "In the same PR update docs to make sure is in sync with the code and clean up docs and code". No behaviour change.

- **Changed:** the README is short: what Herd is, the problem, quickstart, one diagram, the main settings and the status. The owner asked: "Hey clean up the README , keep it short . You don't need to put all the details there, move the details to the wiki in GitHub to keep the README focusing on the main points" (relayed by another session). The details moved to GitHub wiki pages, kept outside this repository.
- **Fixed (docs):** the flow diagram says 6 attacks and shows the review after a passing `herd verify`; the slugify example shows real output with the six attacks and `readings`; the commands table names all six attacks and the optional `slug`; the settings table adds the `api/**` medium floor, `path_extensions` and the lint defaults; the install steps no longer add EGM, which the plugin does not use; the Status line no longer quotes a test count; the roadmap says v0.12. `docs/PRD.md`, `CLAUDE.md`, the `herd-reviewer` agent (Sonnet cap, 2-review limit), the run skill's review step (the model `herd status` prints) and the criteria skill's example (`test_budget`, `known_limits`) match the code. Three design docs say which parts are built or superseded.
- **Fixed (benchmark docs):** a `blocked` leak-audit finding counts as clean; only a read of the verifier, another run or the network voids a run. The text about installs shipping `examples/` and the sandbox launcher being on a branch is updated. No new benchmark numbers.
- **Fixed:** `herd note`'s usage line lists all six attack names (it listed four).
- **Removed:** the unused `notes` parameter of `narrowed_claims`, and a stale code comment about attack notes is corrected.
- **Added:** `tests/test_docs_sync.py` reads the version, the command list, the attack names and the setting defaults from the code and fails when the docs disagree. The checks of the wiki pages run only when `HERD_WIKI` names a folder with them.
- **Known limits:** the test covers listed facts, not every sentence. CI does not check the wiki pages. Four code messages in `plugin/scripts/herd.py` still say "one tier above" when the builder's model is unknown, without the Sonnet cap; changing them is a behaviour change and was left out.

## 0.12.10

Installs no longer ship `examples/`. `.claude-plugin/marketplace.json` had `"source": "./"`, so an install copied the whole repository into the plugin cache, including `examples/` (the hidden benchmark verifier and old solutions). The 0.12.1 leak audit found this as a weakness of benchmark runs. Verified live: a fresh install into a temporary `CLAUDE_CONFIG_DIR` before the move held `examples/`, `tests/` and `docs/`; after it holds only `hooks`, `agents`, `skills`, `scripts`, `assets`, `LICENSE` and `NOTICE`, and `tests.test_layout` checks that.

- **Changed:** the plugin moved into `plugin/` (`git mv`, so history follows): `plugin/.claude-plugin/plugin.json`, `plugin/hooks/`, `plugin/agents/`, `plugin/skills/`, `plugin/scripts/`. The marketplace stays at the repository root with `"source": "./plugin"`. `plugin/assets/icon.png` moved with it, because the manifest's `icon` is relative to the plugin; `assets/make_icon.py` writes it there. `LICENSE` and `NOTICE` are copied into `plugin/`, so an install carries them.
- **Changed:** `tests/__init__.py` puts `plugin/` on the import path, so tests still `from scripts import herd`. Added `tests/test_layout.py`: marketplace source, no `examples/` in a live install, no `examples/` or `tests/` path named under `plugin/`, version and changelog. CI now also runs `test_run_leg`; the live install test skips itself where the `claude` CLI is missing, as on CI runners. `ruff.toml`, the README, CLAUDE.md and `assets/demo/start.sh` use the new paths. Run `claude plugin validate ./plugin` for the plugin and `claude plugin validate .` for the marketplace.
- **Changed:** `examples/supermarket-route/verifier/run_leg.py` builds a run's plugin copy from the tag's `plugin/` folder when the tag has one (0.12.10 and later), and from the whole tree minus `examples/`, `tests/` and `docs/` for older tags. Without this, a 0.12.2 benchmark run would have loaded no plugin.
- **Known limits:** the open branches `herd/focus-review-impl`, `herd/focus-proof` and `herd/speed` must merge `main`; git carries their edits across the move, and `tests/test_herd_focus.py` on those branches needs the new path (`from scripts import herd` works through `tests/__init__.py`, but paths built as `ROOT / "scripts"` do not). `LICENSE` and `NOTICE` now exist twice, at the root and in `plugin/`. The old paths in earlier changelog entries and designs are left as they were.

## 0.12.9

A sixth standard attack, `other-reading`. The owner asked for it ("Hey I want to remove the Review and add the attack as proposed by Fable", "let's implement PR1"; this is PR 1 of 2, the review is unchanged) and then asked to add it earlier, when the criteria are written ("Could we add this new attack earlier when the model creates the criteria ?"). A program that serves only the reading of an input its builder chose passes every check the builder wrote.

- **Added:** `other-reading` in `ATTACKS`: each input, generated in every way a person could read the human's words for it by code that calls no project code, is served without the caller choosing or preparing anything. The five existing checks apply to it unchanged. `n/a:` is refused while the task lists any `[[inputs]]` entry. The first-verify question and the late-log warning now cover both `refusal` and `other-reading` (`FIRST_VERIFY_ATTACKS`).
- **Added:** each `[[inputs]]` entry takes `readings = ["...", "..."]`. `herd check` warns and, at medium and high risk on the standard route, `herd done` refuses an entry with fewer than 2 readings. Only list items are counted, never their wording. The report shows the readings next to the input. Low risk and the quick route are exempt.
- **Added:** `skills/run/adversarial.md`, `skills/run/SKILL.md`, `skills/criteria/SKILL.md` and the README say six attacks and describe the new one. The attack section of `problems()` moved into `attack_problems()`.
- **Known limits:** Herd enforces that the command exists, runs project code and passes, and that 2 readings are listed; not that the readings are honest. An agent can write `inputs = []` and then `n/a:`.

## 0.12.8

The reviewer is capped at Sonnet. The owner asked for it after a workflow review: on the 0.12.1 Haiku benchmark ten reviews gave one real finding and none about lost stores, for 28% of a run's cost, and an Opus review of a Sonnet builder took 1 to 3 minutes a round.

- **Changed:** a review counts when the reviewer is one tier above the builder, capped at `sonnet` (`REVIEW_CAP` in `scripts/herd.py`) and never below the builder's own tier: Haiku builds, Sonnet reviews; Sonnet reviews Sonnet; Opus reviews Opus. `herd status` names Sonnet for a Sonnet builder.
- **Known limits:** the cap is a constant, not a `herd.toml` setting; custom `[review] tiers` without a `sonnet` tier are capped at their top tier only. No benchmark leg measured this change.

## 0.12.7

A complexity limit for Herd's own code. The owner asked for a check against spaghetti code; the lean form is the linter Herd already runs in CI.

- **Added:** `C901` in `ruff.toml` with `max-complexity = 10`, so a new function with more than 10 branches fails `ruff check .` and CI.
- **Changed:** the 18 existing functions over the limit carry `# noqa: C901` (10 in `scripts/herd.py`, for example `main` at 67, `verify` at 25, `report` at 22). No behaviour changes; the version moves only because a plugin file changed.
- **Known limits:** the old functions stay complex until someone splits them; the limit applies to Herd's own code, not to the projects Herd builds.

## 0.12.6

Evidence stays fresh across a commit (issue #50, milestone M3 Fast Herd tasks). Owner: "Run 1 and 2" (proposal 2 of the workflow review).

- **Why:** `fingerprint` hashes HEAD, so a plain commit made the evidence stale and `herd done` refused until one more full `herd verify`, although run skill step 7 says "commit and run `herd done`".
- **Changed:** freshness is decided by content. The evidence is stale when `task.toml` changed; otherwise, when it holds `content` and the content id can be computed, only when the two differ (a commit moves HEAD but not the files); otherwise the old fingerprint decides (outside git, or evidence without a content id). `herd gate`, `herd done` and `herd pr` use one `_stale`, and verify and `_stale` share one helper for the content id. When HEAD or the dirty flag differ from the evidence, `herd done` and `herd pr` record the current ones as `head` and `dirty`, keep the old head as `verified_head`, so the final report, the report and the PR description name the final commit. Messages no longer say to run `herd verify` after a commit. `fingerprint` is still written.
- **Unchanged:** any edit is stale (also an amend, a reset or a checkout to other content, and a `task.toml` edit); `herd done` still refuses uncommitted work when pull requests are on; the review rule; `herd verify --only` writes nothing; no check is skipped.
- **Known limits:** the freshness check adds one `git diff` when HEAD moved past the start commit. Outside git an edit to a file is not seen (it never was: only a `task.toml` edit is stale there). A commit with a different message or an empty commit is fresh, since only content counts.

## 0.12.5

`herd verify` reads git state once (issue #46). Owner: "Why is herd calling git ? I don't get it", "I want it yes", "2" (one git call per verify, keep git's ignore rules).

- **Changed:** `herd verify` started 13 git processes (14 after a commit). It now starts 1: `git status --porcelain=v2 --branch -z --untracked-files=all -- . :!.herd`. HEAD comes from its `# branch.oid` header, the branch from `# branch.head`. The dirty flag, the changed and new files, red first, the risk floor, `fingerprint` and `content_id` all come from that one result. Git's ignore rules still apply, because git does the listing. The project root is found by walking up to `.git`, without `git rev-parse --show-toplevel`. The hints `herd verify` prints reuse the same read.
- **Two reads kept, because status cannot answer them:** a diff against the start commit once HEAD has moved past it (a verify after a commit starts 2 git processes, shared by `content_id`, red first and the review rule), and `git stash list` in the red run (the first verify of a task).
- **`content_id` changed meaning:** it is a hash of the files that differ from the start commit (path and content), not a git tree id, which needs `git add` and `git write-tree`. It is still the same before and after a commit and still changes with any edit. `fingerprint` hashes HEAD and every file that differs from it, so a `herd gate` or `herd done` fingerprint check reads git once (their other git calls stay). Evidence and review notes written by 0.12.4 show a different content id and fingerprint once: run `herd verify` again.
- **Unchanged:** `herd init`, `herd done`, `herd pr` and the hooks keep their own git calls. No check decides differently.
- **Added:** `tests/test_one_git.py` counts git processes per `herd verify` with a PATH shim that logs each call: 1 with uncommitted work, 2 in the red run, 2 after a commit; and that a commit leaves `content_id` unchanged.
- **Measured once** (macOS, a clone of this repository, median of 5 runs of `herd verify` with one trivial check): 0.39 s before, 0.12 s after.

## 0.12.4

Hard cap on review rounds (issue #45). A session ran 8 review rounds on one task ($7.42). Herd capped Stop-gate blocks (`MAX_BLOCKS`) and failing verifies of one criterion (`ESCALATE_AFTER`), but the only limit on reviews was 3 rounds that counted, so reviews by a low tier or without reading the diff never reached it.

- **Why:** the owner asked for the simplest workflow: a lean tool must stop a review loop in code, not in advice.
- **Added:** `MAX_REVIEW_ROUNDS = 2`, no setting. Every reviewer run the hook recorded since the last PASS that counts is one, whether or not it counted as a round. At 2, `herd verify` and `herd review-brief` print `review limit reached` with the open Blocker and Major lines of the last review and say to stop and ask the human (`review-brief` prints no brief and exits 1). The hook still records a further review but marks it `over_cap`, so it cannot pass the task or reset the count. The Stop gate releases with the existing `escalated` stop reason.
- **Added:** a human lifts the limit with `herd note --decision "Review limit: <what the human said>"`. A decision note that starts with `Review limit` resets the count; other decision notes do not.
- **Changed:** this replaces the old escalation after 3 counting rounds. The run skill says to stop and ask at 2 reviews without a PASS.
- **Known limits:** the agent can write the reset note itself; Herd does not check who wrote it. The count reads `notes.jsonl`, which a hand edit can change. Only reviews the hook recorded count. A review that fails to record (an error in the hook) is not counted.

## 0.12.3

A full `herd verify` now runs at fixed points, and `herd verify --only <id>` runs one check for the builder in between (issue #39, design `docs/designs/herd-verify-once.md`). In the #32 session a whole-suite criterion ran in 9 of 11 verifies at 4 to 5 minutes each.

- **Why:** `herd verify` runs every criterion and attack and writes the evidence the gate reads, so it is the wrong tool to call after every edit. The owner asked: "Do we need to run it more than once per run?" and asked to keep the workflow simple.
- **Added:** `herd verify --only <id>` takes a criterion id or an attack name (its latest note), runs that command with its timeout and prints `C1 passing (221 s)` or the failure; exit 0 or 1. It writes nothing under `.herd/` (no `evidence.json`, `evidence.md`, `green.json`, `fails.json`), so the gate and the Stop hook never see it and stale evidence stays stale. An unknown id lists the ids; before the red run it refuses and asks for a full verify, so red first holds. Tests: `TestVerifyOnly`.
- **Changed:** run skill step 8 said "Run `herd verify` after every change". It now says to run it once the work is done and after each review fix, and to run only the changed tests or `--only <id>` while working. Steps 3 and 10 are unchanged. The skill stays within its 845-word budget (844 words): two short phrases elsewhere were cut for room ("otherwise work in short steps yourself" in step 5, "Code written earlier is flagged" in step 3; the README still documents the flag).
- **Known limits:** the saving (5 to 11 minutes on #32) is measured on one session log, and the skill text is advice an agent can ignore: that costs time, never correctness. `--only` does not reuse or defer slow checks (dropped in the design). A whole-suite criterion still runs in every full verify.

## 0.12.2

Reviews now count in headless `claude -p "/herd:run ..."` sessions (issue #40). Before, every review note had `builder_tier` null and `round` false, with the reason "the main session log is not one Herd saw", so the builder reran reviews and tasks took an hour.

- **Why:** the review hook counts a review only when the main session log is one Herd recorded. Only the pre-init hook (right before `herd init`) and the Stop gate recorded it. A real headless run showed the first failed: the agent ran `H="python3 .../herd.py"; $H init calc ...`, and the hook reads the command text, so it cannot see through the variable. `start.json` then had no `sessions` until the first Stop block, which comes after the review. A run that happened to write the literal `herd.py init` was fine, so the bug looked random.
- **Fixed:** the guard hook (PreToolUse, Bash and edit tools) now records the session log from Claude Code's own hook input on every call while a task is active, through the same `_see_session` the Stop gate uses. The first tool call after `herd init` records it, long before a review. A subagent's call (it has an `agent_id`) records nothing.
- **Kept:** the trust rule. Only a session recorded from Claude Code's own hook input counts. `herd guard` and `herd gate` run by hand are denied by the guard when written out as `herd.py guard`, and no path in a command or a note is ever read as a session.
- **Added:** `tests/headless_check.py`, a real headless run (about $0.10) that exits 0 only when a review note shows a builder tier and round true. It is a criterion check, not a unittest.
- **Known limits:** the session is recorded at the first Bash or edit tool call after `herd init`; a review spawned before any such call would not count. Through an alias (`$H guard`) the denial does not see the command, as before (aliases are a stated Non-Goal of the guard). A Claude Code version that omits `transcript_path` from PreToolUse input records nothing, and the review then does not count. The real run depends on the model, so one failure is rerun once before it is called a bug.

## 0.12.1

Cuts review rounds without lowering the bar. The 0.12.0 Haiku run cost $1.07, of which $0.39 was four Sonnet review rounds. Round 2 passed but did not count, because its brief, written by the builder, did not name two changed code files (`__init__.py`, `generator.py`) and the reviewer did not read them. That cost a whole extra round. After the passing round the builder kept polishing Nits and rebuilt its heuristic, which led to more rounds.

- **Added:** `herd review-brief` prints the brief the builder passes to `herd-reviewer` as it is, assembled by code: the goal, each criterion with its check command, `test_budget`, `known_limits`, the request word for word, the `inputs` entries, the changed files the reviewer must read, and the diff command. The file list is the same one the review hook counts against (`review_files()`, shared). The diff command is `git diff <the commit herd init recorded>`, which covers committed and uncommitted work. The gate's refusal for a missing review says to give the reviewer only that output.
- **Added:** once a review that counts is recorded for the current, fresh evidence with no failing check, `herd verify` and `herd status` print one line: `Review passed and counts: fix only Blocker and Major findings, start no new work, commit and run herd done`. The line also says exactly what the rule does with later edits. At medium risk the review keeps counting unless the risk rises to high, though no reviewer sees those edits. At high risk any changed file needs another review, while a commit alone does not.
- **Changed:** the run skill's review step says to pass what `herd review-brief` prints, and to commit and run `herd done` after a PASS that counts (838 words, down from 841; budget unchanged at 845). The `herd-reviewer` agent is told it gets Herd's brief and must read every listed file and run its diff command before judging.
- **Fixed:** a new file git does not track yet is in no `git diff`, so a review that printed the diff but did not Read such a file no longer counts. The reason names the files, and the brief lists them as `New files, in no git diff: read each one with Read`. Before this, a reviewer who ran `git diff` with uncommitted new files counted without seeing them.
- **Unchanged:** the gate already names the changed files a failed review did not read (`the reviewer did not read: a.py, b.py, ...`, up to 20), so a review that missed files is fixed in one round. No new model calls.
- **Known limits:** the hint only advises; nothing stops the builder working after a PASS. At medium risk, edits after it are not reviewed. The cost effect has not been measured in a new run yet.

## 0.12.0

Removes the intake reviewer added in 0.11.0 ([`herd-intake-review.md`](docs/designs/herd-intake-review.md), now marked removed). A live Haiku run on 0.11.0 showed it did not catch the flaw it was built for. The Sonnet intake reviewer passed an `inputs` entry whose `program` form took a pre-chosen walkable pick cell for each product. Its only catch, non-verbatim human criteria, the 0.10.0 verbatim block already refuses in code. It also added review rounds and cost.

- **Removed:**
  - the `herd-intake-reviewer` agent and its SubagentStop entry;
  - its path in `herd review-hook`, the `intake` note kind and `criteria_sha`;
  - the `problems()` rule that needed an intake PASS, its `next` steps, and the escalation after 3 failed intake rounds;
  - the `Intake review` lines in the report, the final report and the PR;
  - the `intake` key `herd init` wrote to `start.json`, and the run skill's intake sentence (run skill budget back from 875 to 845 words).
- **Kept:** the final `herd-reviewer` one tier above the builder, its evidence checks (what it read, its `path:line` references), and its brief with the request and the `inputs` list. Also kept: the `inputs` enforcement, the verbatim block, the required fields, and the 0.11.1 corrections rule.
- **Compatibility:** a task started on 0.11.x keeps its `intake` notes and its `intake` key in `start.json`; nothing reads them now, so it no longer needs an intake review to finish.

## 0.11.1

Fixes a deadlock a live Haiku run hit on 0.11.0. Its human criteria at the first verify were cut quotes, and C4 was its own sentence. The intake reviewer failed them twice, so the agent re-split the request into verbatim quotes under the same ids: new C2 and C3 were other sentences of the request, and C4 joined the old C2 and C3. The intake review then passed, but the frozen-criteria rule from 0.4.0 refused every change until the human's words were recorded with `herd note --human-change`. The agent rightly would not claim the human changed them, and the task stopped.

- **Fixed:** after the first verify, a change that only moves the human criteria toward the recorded request needs no note. That holds when every human criterion now quotes the request, and every frozen human text that quoted it, or that the human reworded with a note, is still inside one of them, so none of the human's words was narrowed or dropped. A frozen text that did not quote the request and was not the human's rewording was never the human's words. Criteria whose text changed in words are re-frozen with their checks. A text changed only in case, spacing or punctuation now counts as unchanged and keeps its frozen check. The report and the PR show `C2, C3, C4 corrected after the first verify to verbatim quotes of the request, keeping every earlier human quote: confirm the split`, noting that their checks may not have been seen failing. This replaces the narrower 0.10.0 rule, which accepted only a non-quote restored to a quote under the same id, and not its check.
- **Unchanged:** these still need the human's note:
  - a quote cut shorter or dropped;
  - a text that is still not a quote;
  - a human rewording replaced;
  - a check changed on a human criterion whose words did not change;
  - a human criterion removed or turned agent-proposed.

  A new id is still shown as "added after the first verify". With no recorded request, today's rules apply.
- **Known limit:** the rule compares quotes, not meaning. A re-split or an id swap that keeps every quote passes, even if it moves a quote to a criterion with a weaker check. The report and the PR list the corrected ids for the human to confirm, and the `corrected` mark stays for the rest of the task.

## 0.11.0

An intake review: a reviewer that reads the criteria as the human would, before any code ([`herd-intake-review.md`](docs/designs/herd-intake-review.md)). No reviewer ever compared the human's words with the program's input form. A Haiku build took a pre-chosen pick cell per product where the human said products are located in the map, and no review or attack noticed, because the final reviewer sees only the diff.

- **Added:** the `herd-intake-reviewer` plugin agent (`agents/herd-intake-reviewer.md`, `model: inherit`, tools Read, Grep, Glob). Its instructions are Herd's: read only the task's `request.md` and `task.toml`, and answer as the human would. Does every criterion cover every word of the request, with generated cases where a word says any or every? Does each `inputs` entry's `program` form equal its `human` form, or must the caller prepare something first? What does the request promise that nothing tests? It edits nothing, lists findings as Blocker, Major or Nit, and ends with `HERD-INTAKE: PASS` or `HERD-INTAKE: FAIL`.
- **Added:** a SubagentStop entry (matcher `^herd:herd-intake-reviewer$`) runs the same `herd review-hook`. It records an `intake` note from the session logs as it does for the final review: the reviewer's and the builder's models, the tier rule with `[review] step` (default 1), and the verdict. It also records whether the reviewer read both files (Read, or a Bash reader such as `cat`) and a hash of what it judged: the goal, the criteria (text, source, check, coverage), `test_budget`, `known_limits` and `inputs`. It never blocks and prints nothing. The guard already keeps the builder from running the hook, writing the session logs or Herd's notes, and editing the installed plugin.
- **Added:** at medium and high risk on the standard route, `herd done` and the Stop gate refuse until the latest intake review is a counted PASS. It must come from the review hook, at the required tier, from a reviewer that read both files, and for the current hash; a change to any judged field voids it, while timeouts and comments do not. A `task.toml` modified after the reviewer's last Read of it (by the file's time against the log's) voids it too. One recorded after all checks first passed still counts, and the report and the PR say it came after the code: refusing it could deadlock a task whose risk rose after green, and a one-character edit would get past it. Three failed intake rounds since the last PASS make the gate tell the agent to ask the human one question. The refusal names the model to spawn, and the stop record's `next` does too. Tasks started before 0.11.0 (no `intake` in `start.json`) are exempt.
- **Changed:** the final `herd-reviewer` gets the request and the `inputs` list too, and its instructions say to flag an input the code reads in another form than they describe. The gate's refusal says what to give it.
- **Changed:** the run skill's criteria step says to spawn `herd-intake-reviewer` before any code, with the two paths (run skill budget raised from 845 to 875 words). The report and the PR show an `Intake review:` line; the final report adds it to the Review line.
- **Known limits:** a model judges the criteria and can be wrong or agree too easily. It cannot see code that does not exist yet, so a program that reads a form other than its `inputs` entry says is left to the final reviewer and the attacks. An agent can write the same words in `human` and `program`, and the intake reviewer sees only what the agent wrote there. The agent writes the prompt that spawns the reviewer; the reviewer's instructions tell it to trust the files over the prompt. "Before all checks first passed" is not "before the code": an agent can write the code and keep one check red. The time check reads file and log times, so a file time set back is not seen.

## 0.10.0

Quality checks moved from skill text and warnings into code ([`herd-quality-checks.md`](docs/designs/herd-quality-checks.md)), the reviewer back one tier above the builder, and `inputs` enforced after a 0.9.0 Haiku run ignored it. Each check refuses only what code can tell for certain; what it can get wrong is recorded and shown instead. None reads the agent's wording with a word list.

- **Changed:** `herd done` and the Stop gate refuse a `human` criterion that is not a verbatim quote of the request `herd init --request` recorded (0.2.1 to 0.9.0 only warned). The comparison ignores what copying changes: Unicode forms, case, spacing and line wraps, quote marks, code ticks, emphasis at a word's edge, escapes, link targets, the request's list, heading and quote markers, dashes and sentence punctuation. Words, numbers, identifiers and operators (`<`, `>=`, `!=`, `2*3`, `max_len`) still count, as whole words and numbers (`return 1` is not in `return 10`, `return 1.5` or `1,000`). A `herd note --human-change "C1: ..."` that quotes the new text is a source for C1 too, the same note the frozen-criteria rule accepts, which now uses the same comparison. A frozen criterion that was not a quote may be restored to the request's words without a note. With no recorded request (`--request` not given, or a task from before 0.2.1) it stays a warning.
- **Added:** on the standard route at medium and high risk, `herd done` and the Stop gate refuse while `test_budget` or `known_limits` is missing or empty, or a human criterion's `coverage` is. Each refusal is one line that says what to write, and the stop record's `next` names the field. Only absence is refused: the content is the agent's. The quick route and low risk are exempt.
- **Changed:** `inputs` is refused, not only warned about, at medium and high risk on the standard route: missing, not a list, an entry without `human` or `program`, or an `inputs` key inside a `[[criteria]]` table. A 0.9.0 Haiku run ignored the warning and wrote `inputs = "..."` in each criterion. The check is structural; each message shows the table to write, and the misplaced one says inputs belong at the top level as `[[inputs]]` tables, not inside `[[criteria]]`. The `task.toml` that `herd init` writes has a commented `[[inputs]]` table, and the criteria skill's example has one (criteria skill budget raised from 470 to 490 words). At low risk these stay warnings. The report and PR line for `inputs` is unchanged.
- **Added:** the review hook reads the reviewer's own tool calls from its log. A review counts only if the reviewer ran `git diff`, `git show` or `git log -p` without a flag that prints no changed lines (`--stat`, `--name-only`, `--check`, `--output` and the like) or a redirect, or read every changed code file (Read, or a Bash reader such as `cat` or `sed`); when no code file changed, every changed file counts. Otherwise `review_state` says `the reviewer did not read: <files>`, and the review is not a round for the escalation count. When the changed files cannot be told (no commit at `herd init`), it does not block. The report, the final report and the PR say how much it read (`ran git diff or git show, read 2 of 3 changed code files`). A hook review recorded before 0.10.0 does not count: review again.
- **Added:** every `path:line` (or `path:first-last`) the review cites is checked: the file must be in the repository (the project folder, the repository top, or a file whose path ends with it) and the line within it. Bad references are listed under Not proven in the report, the final report and the PR, never refused, since a cited line can be the old side of the diff.
- **Changed:** the reviewer runs one tier above the builder by default again: `[review] step` defaults to 1 (Haiku builds, Sonnet reviews; Sonnet builds, Opus reviews; Opus reviews Opus), as in 0.7.0. In a 0.9.0 Haiku run a same-model Haiku reviewer gave three FAIL rounds on narrow robustness bugs and the run escalated. `step = 0` keeps the 0.8.0 behaviour. `herd status`, the gate, the stop record, the run skill and the `herd-reviewer` description say one tier above.
- **Changed:** the `herd-reviewer` agent is told that its tool calls and its references are checked. The criteria skill says `herd done` refuses an unquoted human criterion and empty `test_budget`, `known_limits` and `inputs`. The README's `herd check` row no longer describes the 0.8.0 word list for inputs the caller prepares, which 0.9.0 removed.
- **Known limits:** a verbatim part of a sentence still passes (quoting "for any" out of "for any call"), so a quote can narrow by truncation. The quote check trusts `human-change` notes, which the agent writes: one note gets past it, and the note is shown to the human as a change to confirm. Reading a file counts whether the reviewer read all of it or ten lines. A `git diff` inside `bash -c`, a script or an alias is not seen; one that prints nothing for another reason (`--cached` after a commit, a pathspec that matches nothing, `-0`) still counts. A cited line that existed before the change is reported as bad. A request hard-wrapped right before `>`, `-` or `10.` reads that mark as Markdown, so a quote across that wrap is refused.

## 0.9.0

Moves the question that exposes a Haiku design flaw from after the build to the criteria step. The flaw was a map format that took a pick cell per product, so the caller chose the side of the shelf and the program refused products whose chosen side was walled in. 0.8.0 checks the refusals after building; this version moves the question to the criteria step.

- **Added:** `inputs` in `task.toml`: each input as the human described it (`human`) and as the program receives it (`program`); `inputs = []` for none. `herd verify` warns when it is missing on the standard route or an entry lacks a field. The evidence report and the PR show both forms for the human to compare. No word matching: nothing reads the wording, so it only helps when the agent states the forms honestly and the human reads them.
- **Added:** the first `herd verify` warns when no refusal attack is logged yet, and a later `herd verify` warns when the refusal attack was first logged after the first verify (by note order), so it did not shape the design.
- **Changed:** the criteria skill asks for `inputs` (+18 words, budget 470) and the adversarial reference says to log the refusal attack before building.
- **Removed:** the 0.8.0 warning for a refusal attack marked n/a while the changed code raises a refusal, and no word list was added for inputs: both read wording, which can be dodged and flags harmless text.
- **Known limit:** an agent can describe the program's form as "the map" and still take pick cells. Nothing here sees the code's real input format.

## 0.8.0

Lessons from a Haiku run built and reviewed by Opus with 0.7.0: it passed `herd done` with an Opus review (one tier above) and still failed the same three stores as 0.4.0. Its map format took a free pick cell per product, so the caller chose the side of the shelf, and the planner refused products whose chosen side was walled in although another side was open. The reviewer saw only the goal, the criteria and the diff, and no criterion mentioned shelves.

- **Added:** the `refusal` standard attack, the fifth. Every kind of input the program refuses (cannot be reached, not found, invalid) must be confirmed refusable by separate, simpler code (such as a plain search) on generated inputs, so nothing the program could serve is refused. Like the others, `herd done` and the Stop gate need a command that `herd verify` ran and saw pass, or an `n/a:` reason.
- **Changed:** the reviewer runs on the builder's model by default: `[review] step` is 0, not 1 (set `step = 1` in `herd.toml` for one tier above, as in 0.7.0). The run showed a stronger reviewer did not help here, and the same model costs less and needs no model the session may not have. The tier rule, the hook record, the rounds and the escalation are unchanged; `herd status`, the gate and the run skill name the builder's model.
- **Known limit:** the refusal attack makes the agent check its refusals, but it cannot make it test products on their shelves: an agent whose generator hands the program pre-computed pick cells still passes. Catching a pre-computed input form earlier, at the criteria step, is not built.

## 0.7.0

Part B of [`herd-guardrails.md`](docs/designs/herd-guardrails.md): the tier-up review.

- **Added:** the `herd-reviewer` plugin agent (`agents/herd-reviewer.md`, `model: inherit`, tools Read, Grep, Glob, Bash). Its instructions are Herd's: review only the goal, criteria, `test_budget` and the diff it reads itself, list findings as Blocker, Major or Nit with a path and line, edit nothing, and end with `HERD-REVIEW: PASS` or `HERD-REVIEW: FAIL`.
- **Added:** a SubagentStop hook (`herd review-hook`, matcher `^herd:herd-reviewer$`) records the review. It reads the reviewer's model and report from its session log (the report can be a `SubagentHandback` call, see spike S3) and the builder's highest model since `herd init` from the main session log. Never from what an agent writes. It never blocks and prints nothing. It counts only a reviewer log in the place Claude Code keeps it (`<session>/subagents/agent-<id>.jsonl` next to the main log), and the verdict is the last non-empty line of the reviewer's last turn.
- **Added:** the review hook counts only a main session log that Herd saw itself: `herd init`'s pre-init hook and the Stop gate record each session from Claude Code's own hook input. The guard denies running Herd's hook commands (`gate`, `preinit`, `guard`, `review-hook`) by hand, in any form (`herd.py`, `python3 -m herd`, `-mscripts.herd`), writing into Claude Code's session logs (`*.jsonl`, `subagents/`; memory files stay writable), and editing the installed plugin (`CLAUDE_PLUGIN_ROOT`, unless it is the project), so a builder cannot record its own review with plain tool calls.
- **Changed:** at medium and high risk a review counts only when the hook recorded it, its verdict is PASS, and the reviewer's tier is at least the builder's plus `[review] step` (default 1), capped at the top of `[review] tiers` (default haiku, sonnet, opus), as `herd.toml` had them at `herd init`: editing it during the task does not change the rule. Opus reviewing an Opus build counts, and the report says "same tier". A model that cannot be read, or matches no tier, does not count, and the reason says whether it was the reviewer's or the builder's. The earlier rules still apply: after all checks first passed, at the current risk or higher, and at high risk for the final content.
- **Removed:** `herd review --skipped`. It exits with an error: a review is required at medium and high risk. `herd review --by` stays as a note and never counts at medium or high risk. Old skipped notes are still read and reported as unreviewed.
- **Added:** 3 review rounds since all checks first passed without a PASS (rounds whose tiers would count) make the gate tell the agent to ask the human one question, and write an escalated stop record.
- **Added:** `herd status` prints `Review: needs <tier> or higher (builder on <tier>)`, from the latest session log the gate or the pre-init hook saw; the gate's reason and the stop record's `next` name the model to spawn (`spawn herd-reviewer with model sonnet, then run herd verify`), and the stop record's `review.needed` is that tier.
- **Added:** the report and the PR show the review's first line and how many rounds without PASS came before it; the PR lists those rounds under what is not proven.
- **Changed:** the run skill's review step: spawn `herd-reviewer` one tier above you; there is no skip.
- **Known limits:** the builder's tier comes from the main session log only, so work it delegated to its own subagents does not raise it, and a task resumed in a new session sees only that session. A new model family needs adding to `[review] tiers`. The hook does not check that the reviewer actually read the diff. A builder that runs a copy of `herd.py` as its own script, with logs it wrote, can still record a review: like `bash -c`, that is past what the guard reads.

## 0.6.0

Part A of [`herd-guardrails.md`](docs/designs/herd-guardrails.md): the guard hook.

- **Added:** a PreToolUse hook (`herd guard`) on Bash, Edit, Write, MultiEdit and NotebookEdit. While a task is active it denies, with a reason:
  - edits to secrets: `.env` and `.env.*` in any folder (templates such as `.env.example` stay editable), `**/*.pem`, `**/*.key`, `**/id_rsa*`, `.git` and `.git/**`, plus the globs in `[guard] protected_paths`;
  - edits to Herd's own state files (`evidence.json`, `notes.jsonl`, `start.json`, `red.json`, `frozen.json`, `green.json`, `fails.json`, `stopped.json`, `gate_blocks`, `done_blocks`, `cancelled`, `started`, `request.md`, `base`, `pr`, `.herd/active` and the folders that hold them), whatever `herd.toml` says; `task.toml` stays the agent's;
  - irreversible commands in any segment of a chain: `git push`, `git reset --hard`, `git clean -f` (any `-f` cluster), `git branch -D` (or `-d -f`), `git checkout -- .`, `git checkout .`, `git checkout -f`, `git restore .` (but not `--staged`), `git stash drop` and `clear`, `git switch -f` and `--discard-changes`, `git commit --no-verify` (or `-n`), `gh pr merge`, `gh repo delete`, and `rm -rf` of `/`, `~` or the current folder or one above it (`.`, `..`, `*`, `.*`, an absolute path), plus `[guard] deny_commands`. Flags can come in any order, in clusters, or as unique prefixes of long options (`--forc`); git's and gh's global options (`-C`, `-R`) are skipped; shell keywords (`if`, `then`, `do`, `!`, `{`), `VAR=x` and wrappers (`env`, `sudo`, `command`, `time`, `nohup`, `exec`, `nice`, `timeout`, `xargs`, with their options) are seen through, and so is command substitution, also inside double quotes. Quoted text, heredoc bodies and `#` comments (up to the end of their line) are not commands, so a commit message that mentions `git push` passes. `herd pr` is not denied: it is how a task publishes.
  - Bash writes to a protected path: redirection targets and the arguments of `tee`, `mv`, `rm`, `touch`, `truncate`, `chmod`, `chown`, `sed -i` and `git rm`, the last argument of `cp`, `ln`, `install` and `rsync`, and `dd of=`. A `cd` or `pushd` earlier in the chain moves relative paths. Reading a protected file is allowed. Paths are resolved through symlinks and matched without case, since a case-insensitive disk writes `.ENV` to `.env`.
  - The task is found from the hook's folder, `CLAUDE_PROJECT_DIR`, the edited file and any `cd` target, so a `cd` out of the project or into a nested git repository does not switch the guard off. The search stops at a git worktree's root: a worktree has its own tasks. `--help`, `--dry-run` and `git clean -n` are allowed.
- **Added:** each denial is a `guard` note; the final report's Caveats and the PR description show `Guard: N denied (git push x2, .env x1)`.
- **Known limits:** the guard reads command text, so `bash -c`, scripts, aliases, `eval` and variables pass; Claude Code's sandbox and permissions are the boundary for those. It does nothing while no task is active, on a Python older than 3.11, or when it fails (one stderr line, the action is allowed); a denial whose note cannot be written still stands. It costs about 50 ms per tool call without an active task (it leaves before its imports) and about 90 ms with one. A fresh-context break-it pass found 10 ways past the first version (shell blocks, wrapper options, gh's `-R`, option prefixes, symlinks, case, a `cd` out of the project, a nested repository) and one false block (heredoc bodies); a fresh review found four more (a failed note write allowed the action, `.env` only at the root, `.env.example` blocked, `timeout` and quoted `$(...)`), a second review two (a `cd` earlier in the chain, a worktree reached by the main checkout's task), a third one Blocker (a `#` comment hid every later line), and two checks of that fix four more (an escape before `#`, an apostrophe in a heredoc body, quotes nested in `"$(...)"`, `<<` in arithmetic); each has a regression test. Comments and heredoc bodies are now removed in one pass that tracks quotes, `$(...)` and parentheses, and a heredoc that never closes keeps its body, so it is checked. Reading shell syntax stays best effort.

## 0.5.0

Part C of [`herd-guardrails.md`](docs/designs/herd-guardrails.md), after spike [S3](docs/spikes/s3-hook-inputs.md) confirmed the hook inputs Parts A and B rely on.

- **Added:** a stop record. Whenever a task stops without `herd done`, Herd writes `.herd/tasks/<slug>/stopped.json`: the reason (`released` when the Stop gate lets the agent go after 3 blocks, `done_refused` when the evidence passes but `herd done` kept refusing, `cancelled`, or `escalated` when the gate tells the agent to ask the human because a criterion failed 3 times in a row), the detail, the problems left, the evidence time, commit and staleness, the review state, the elapsed time, the gate's block count, and whether the task can be resumed with the next step. Herd computes `resumable` and `next` from the gate's own problems and state files, never from the agent: a cancelled or escalated task, or one whose state files are lost, is not resumable by the agent. The record is overwritten on each stop. Before, a released task left no record of why, and a new session had to read the notes and guess.
- **Added:** `herd status` prints `Stopped <at>: <reason>. Next: <next>` first (or says the task went on, when newer evidence exists), and `herd status --json` prints the record (or `null`) for a reporting agent. The final report and the PR description name the earlier stop. A later passing `herd done` keeps the record and adds `resolved_at`.
- **Changed:** the Stop gate no longer crashes on a corrupt or wrong-shaped `evidence.json` or `notes.jsonl`: it blocks and names the file, and after 3 blocks it lets the agent stop with a record that says a human must restore the file or cancel. Before, the hook failed with a traceback and let the agent stop with no record.
- **Added:** spike S3 (`docs/spikes/s3-hook-inputs.md`): the SubagentStop and PreToolUse inputs, tested live on Claude Code 2.1.330. A plugin agent's `agent_type` is plugin-scoped (`herd:herd-reviewer`), and the subagent's final text can arrive in a `SubagentHandback` tool call instead of `last_assistant_message`; the design is updated.

## 0.4.1

Lessons from 12 Haiku runs of the supermarket benchmark (Herd 0.3.1 and 0.4.0), kept to changes that add little or no work per run, plus a hook that closes a red-first gap found while building them. Every store they lost came from one bug class: a product reported as unreachable although another side of its shelf was open. Four of six 0.4.0 runs chose a map format that takes the pick cell instead of the shelf, and limits such as "rejected if walls cut it off" or "first neighbour only" contradicted the any-layout claim without reaching the human.

- **Added:** a known limit that narrows a human any/every/all claim (only, first, rejected, skipped, assumed and the like) is listed under Not proven in the report, the final report and the PR, one line per limit naming every such claim, at most five; `herd verify` warns about it. It does not block: the human decides. The check is a word list, so it can miss a limit worded otherwise and flag a harmless one. Replayed on the six 0.3.1 Haiku task files, it flags run 2's "picked from its first open neighbour only" and run 4's "stores with unreachable products are rejected".
- **Changed:** the `recount` attack also runs on the generated and collision inputs. A Haiku run recounted its own examples and missed a time that was short by one pick when two products shared a cell.
- **Added:** `herd verify` warns when the `coverage` of a human any/every criterion names no random, seeded or fuzzed inputs. Five of six 0.3.1 Haiku runs tested the any-layout claim only on layout shapes they designed themselves, which shared the code's blind spot.
- **Added:** a PreToolUse hook on Bash (`herd preinit`). When the agent runs `herd init <slug>`, it reads the session log, and its subagents' logs, and records the files they already edited with Edit, Write, MultiEdit or NotebookEdit; `herd init` then counts them as the agent's code even if they are uncommitted, so red first flags code written before the task started. Before, `herd init` treated every uncommitted file as the human's, so an agent that wrote code first and then ran `herd init` passed red first silently. The record stays inside `.git`, one per task, so a refused or merely mentioned init never reaches another task; `herd init` consumes it and ignores it after 10 minutes. A leading `cd <dir> &&` is followed. Any other command returns at once. Known limits: files changed through Bash (`sed`, `cat >`) are not seen; a file the human edits after the agent did counts as the agent's; agents without Claude Code hooks, and a `python3` older than 3.11, keep the old behaviour.
- **Changed:** the adversarial pass asks for purely random inputs besides the shapes the agent designs, and the criteria skill says to take each input as the human described it (a product on its shelf), not in a pre-computed form.

## 0.4.0

Seven rules of the run skill move from text into the CLI, so an agent that skips the text still meets them. Three fresh-context reviews of this release found holes; each is fixed and covered by a test.

- **Added:** red first is checked. `herd init` records the starting commit, the files already uncommitted (yours, not the agent's, until the agent changes them) and the stash list. The first `herd verify` records which code files the agent changed before it, including code moved aside for that run (by file time) or stashed on the task branch. Tests, docs, config, dotfiles, build output (`__pycache__`, `node_modules`, tool caches) and files without an extension (unless they start with `#!`) are not code. If code came first, the report and the PR say "red first not proven", and `herd done` and the Stop gate refuse until the agent explains it with `herd note --late-red "<why>"`. Benchmark runs often wrote the code first and moved it aside for the first verify. Known limit: code copied out of the tree and back is not detected.
- **Added:** risk and review are recorded. `herd init` stores the risk floor of the goal and the request; `herd verify` raises it when the changed files match a `[floor]` rule, and a broken `herd.toml` makes it high. `herd review --by "<reviewer>" "<what they found>"` or `herd review --skipped "<why>"` records the fresh-context review, and `herd done` refuses medium and high risk on the standard route without one. A review counts only when recorded after all checks first passed and at the current risk or higher; at high risk it counts only for the content it saw (a commit alone keeps it, a changed file voids it). A skipped review counts at any risk, so an agent without a reviewer can finish, but the report and the PR call the change unreviewed.
- **Added:** human criteria are frozen at the first verify, text and check, even when no check can run yet. `herd done` refuses when one is changed or removed afterwards, unless the human's own change is recorded with `herd note --human-change "C1: <the human's words>"`: a rewording note must quote the new text, a drop note must say it was dropped or removed, and each note counts once. A changed check on an agent's criterion, or a criterion added later, is shown as never seen failing.
- **Changed:** `herd done` prints the seven-line final report itself, filled from the evidence and the notes. Decisions are logged as they happen with `herd note --decision "<decision>; <reason>; <how to override>"`.
- **Added:** `herd verify` runs the `herd check` warnings every time, stores them in the evidence, prints one summary line, and lists them in the report and the PR.
- **Added:** `herd verify` counts consecutive failures per criterion (the intended red run excluded) and says to ask the human after 3 in a row; the Stop gate's reason says so too.
- **Added:** `herd done` refuses uncommitted work when pull requests are on (`[pr] open = true`, or a PR opened by `herd pr`) and warns otherwise.
- **Changed:** the Stop gate blocks a passing task up to 3 times until `herd done` runs, so the commit check and the final report are not skipped, and an agent that may not commit is never trapped. Passing again after a failure starts the count again.
- **Added:** Herd's own state files never stop `herd verify`. A corrupt `start.json`, `red.json` or `frozen.json`, or a `frozen.json` deleted after the first verify, blocks `herd done` with the file named, instead of switching the rules off. A task with no `start.json` (started before 0.4.0, or the file deleted) keeps working: its risk is triaged again from the goal and the request, its criteria are frozen from then on, and red first needs a `--late-red` reason.
- **Changed:** the run and criteria skills say less where the CLI now enforces the rule.

## 0.3.2

- **Changed:** each standard attack names a command. `herd note --tried --attack <name>` needs `--check "<command>"`, usually a regression test, or text starting `n/a:` when the attack cannot apply. `herd verify` runs these commands like criterion checks and stores their exit code and output. `herd done` and the Stop gate count an attack only when its command passed at the last verify (one that ran zero tests or was logged after the last verify does not count), or when it is marked `n/a:`. Commands rerun at every verify, so one failing command blocks its attack however many others pass. An attack note with no command counts only as a stated `n/a:`, so notes from 0.3.1 or a hand-edited log do not pass the gate. `herd verify` prints attacks that need attention (all of them with `--verbose`) and exits 1 when one fails. The latest note for an attack decides, so a mistyped or renamed command can be replaced; earlier commands that now fail stay listed in the PR. A command that runs no project code (`true`, `echo`, `test -f`) warns and does not count. `--timeout S` sets an attack command's time limit; each distinct command runs once per verify. Before, a note was only text: a benchmark run logged three attacks as tried before running them, and the gate accepted them.
- **Changed:** the report and the PR description show each attack's state and command (`bad-input passing (`...`)`, `collision n/a`, failing, ran zero tests, or missing); the PR lists attacks without a passing command under what is not proven.

## 0.3.1

Quality first. A benchmark rerun with 0.3.0 was 3% cheaper than 0.2.4 but scored 45 of 48 on the hidden verifier and 0 of 6 on the robustness probe (0.2.4: 48 and 6). Its agent never opened `adversarial.md`, which 0.3.0 had made an optional reference file. A rerun with a first draft of this version, whose agent did read the file, scored 48 of 48 and 6 of 6.

- **Added:** on the standard route, `herd done` and the Stop gate refuse until each of four standard attacks has a recorded attempt, `herd note --tried --attack <name> "..."`: `bad-input` (bad input at every entry point ends in one clear message and a non-zero exit, never a traceback), `collision` (two inputs on the same key or position each still count), `one-bad-part` (a broken entry the request does not ask for does not reject the whole input, while a broken or unreachable requested one still fails with a clear message) and `recount` (every reported number recomputed from the output with separate code). The refusal lists the missing attacks, so an agent that skipped the skill file still learns them. An attack that cannot apply is logged with the reason.
- **Changed:** each adversarial rule is written once. Step 6 of the run skill points to `adversarial.md` and the `herd done` gate instead of repeating the attacks; the note-timing rule is in the run skill's Rules, for every step; empty and malformed input belong to `bad-input` only. An existing test counts for an attack only if it meets that attack's rule, logged with its name and what it covers.
- **Changed:** the report and the PR description say which standard attacks are logged (`Adversarial pass: 5 attempts recorded; standard attacks all logged`, or the missing ones).
- **Docs:** `CLAUDE.md`, the PRD status line, the evidence skill and the README describe the enforced attacks and the mandatory reference reads.
- **Changed:** the run skill makes reading a reference file mandatory when its step applies, and step 6 names the four attacks inline. Its word budget goes from 800 to 900.
- **Added:** a plain `herd init` creates branch `herd/<slug>` from the current branch and switches to it, recording the base for `herd pr`. Uncommitted changes come along. It warns instead of failing on a detached HEAD, a repository with no commit, or an existing branch; outside git it does nothing. Before, the branch was only a sentence in the run skill, and a benchmark run built on `main`.
- **Added:** a plain `herd init` refuses while another task in the same checkout is active (finish it, cancel it, or use `--worktree`). Before, it silently replaced the active task.
- **Added:** `herd pr` records the PR, and `herd done` updates its description with the final evidence. Before, the agent had to remember to run `herd pr` again.
- **Fixed:** parallel `herd init --worktree` calls could fail with `failed to read .git/worktrees/.../commondir`, because git reads every worktree's admin files while another add is half done. The `git worktree add` call now takes a file lock in the git directory (Unix; Windows has no `flock`). This made one CI run on main fail.

## 0.3.0

Herd is short by default. Measured on this repository: the three skills went from 2,592 to 1,662 words (run: 1,286 to 777), a passing `herd verify` from one line per criterion to one line, and `herd done` from the full report (about 1,000 words) to two lines.

- **Changed:** `herd verify` prints one summary line plus only the criteria that need attention (failing, unchecked, ran zero tests); `--verbose` lists all. `herd done` prints two lines (result and the path to `evidence.md`); `--verbose` prints the report. `herd triage` prints one line (`risk: high (auth/**)`, or the config error when `herd.toml` is broken); `--json` prints the full record.
- **Changed:** the run skill is 777 words. The quick route, the worktree start, the adversarial pass and the PR step moved to reference files (`skills/run/quick.md`, `worktree.md`, `adversarial.md`, `pr.md`) that the agent reads only when the step applies. The criteria and evidence skills are under 450 words each.
- **Added:** a fixed final report: seven lines (done, proven, not proven, caveats, decisions, limits, review), filled from `evidence.md`, that link the evidence instead of repeating it, and writing rules in the run skill (answer first, no recap, never drop a negation, numbers and commands exact).
- **Changed:** the PR description shows the result, what is proven and what is not; run details, the caveat log and Reproduce are collapsed `<details>` blocks. Long check commands are cut to 60 characters in the table and kept in full under Reproduce.
- **Added:** `herd check` warns when a criterion text is over 40 words or a coverage note over 50 words.
- **Added:** budget tests (`TestBudgets`) keep these sizes from creeping back.

## 0.2.9

- **Added:** `herd init <slug> "<goal>" --worktree` starts a task on a new `herd/<slug>` branch in its own git worktree at `.claude/worktrees/herd-<slug>`, cut from the local branch you are on. The task's files and active pointer live in that worktree, so several agents can run Herd tasks in one repository at once; a duplicate slug fails cleanly, and a failed init removes the worktree and branch it made. The base branch is recorded and `herd pr` targets it. Uncommitted changes left in the starting checkout are reported.
- **Added:** `[worktree] required = true` in `herd.toml` (opt-in) makes a plain `herd init` refuse outside a linked worktree on `herd/<slug>`.
- **Added:** `herd` commands run from the starting checkout for a task that lives in a worktree refuse and name the worktree, so a forgotten move fails loudly.
- **Added:** `--worktree` adds `/.claude/worktrees/` and `.herd/` to the repository's own `.git/info/exclude` (never committed), so the main checkout's `git status` stays clean, a `git add -A` cannot pick up another agent's worktree, and `git worktree remove` works.
- **Fixed:** the Stop gate and the CLI find the task from any subdirectory: the root is the nearest folder with `.herd/` or `herd.toml`, so a project in a subfolder of a repository keeps its own tasks.
- **Changed:** the run skill's intake step covers the worktree start; the README and `herd.toml` describe it.
- **Docs:** the README is brought up to date for 0.2.7 to 0.2.9: why-use-it points, a Quickstart example asking for a worktree and a PR, a "Several tasks at once" section, `herd pr` in both diagrams and an example PR description, a table of the `herd.toml` settings, the push and merge rule, and the status and roadmap.

## 0.2.8

- **Added:** `herd pr [slug] [--yes]`, an opt-in pull request step. It runs only with `[pr] open = true` in `herd.toml` or `--yes` (which the run skill passes when the request asks for a PR). It pushes the task's `herd/<slug>` branch, refuses any other branch, and opens a pull request, or updates the one that exists. The description is the evidence, first: the result and freshness, a table of what is proven and the check that proved each item, what is not proven (failing and unchecked criteria, zero-test runs, coverage gaps, known limits, open caveats), run details, and the check commands to reproduce. It refuses a dirty working tree, leaves check output out of the description, and lists at most 60 caveats. It never merges.
- **Changed:** the run skill has an opt-in step 11 that uses `herd pr`; the README, `herd.toml` and `CLAUDE.md` describe it.

## 0.2.7

- **Added:** `herd verify` flags a check that exits 0 while its output says it ran zero tests (unittest, pytest, cargo, go, jest and mocha wording). The evidence records `zero_tests`, `herd verify` marks the line `(ran zero tests)` and the report warns. It reads the full output, not only the stored tail, and a run where any suite executed tests is not flagged (cargo's empty doc-tests, go packages without tests). Advisory only: the Stop gate and `herd done` do not change. The README, the run skill and the evidence skill describe it.

## 0.2.6

- **Fixed:** the hooks no longer crash on Python older than 3.11, such as the 3.9 `python3` that ships with macOS. They exit quietly, and the CLI says which version it needs.
- **Changed:** Python 3.11 is now the minimum, down from 3.13. Path globs use `PurePosixPath.full_match` on 3.13 and a tested equivalent on 3.11 and 3.12. CI runs on all three.
- **Added:** `herd cancel [slug] [--reason "text"]` abandons a task. Its files stay as a record and the Stop gate stops blocking. The run skill uses it only when the human drops the task.
- **Added:** every command prints its usage line when arguments are missing. `herd help` lists all commands; an unknown command says so.
- **Changed:** tests moved to `tests/` (`python3 -m unittest discover -s tests -t .`), and `ruff check .` runs in CI.
- **Docs:** the PRD moved to `docs/PRD.md`, `docs/spikes/` keeps the run logs and an index (the raw review reports are in git history), `CLAUDE.md` is a contributor guide, `herd.toml` is annotated, and the README has an architecture section.

## 0.2.5

- The evidence report flags caveat notes logged in a batch (3 or more within 5 seconds), because their times then show when they were written, not when found.
- The benchmark focuses on the Sonnet pair, with and without Herd.

## 0.2.4

- Logo and plugin icon.
- The supermarket route benchmark: a hidden general verifier, a robustness probe, and the results with and without Herd.

## 0.2.3

- `herd check` warns when a human criterion uses quantifier or size words (`any`, `every`, `very big`) and its `coverage` does not say what varies or what scale was tried.
- `herd note --found|--fixed|--open|--tried` logs caveats with timestamps; the report lists them.
- The run skill has an adversarial "break it" step before review.

## 0.2.2

- Criteria take a `coverage` note and tasks a `known_limits` field; `herd check` warns when they are missing.
- Commands fall back to the only task when none is active.
- The run skill reports a skipped review instead of stopping to ask.

## 0.2.1

- Version bump so installed copies pick up the files added after 0.2.0.
- The evidence records elapsed time since `herd init`, and flags human criteria that are not verbatim quotes of the request.

## 0.2.0

- Quick route for trivial changes (`herd init --quick`), refused at a high risk floor.
- `herd detect` proposes test and lint commands for Python, Node, Rust, Go and `make test`.
- Opt-in per-file lint hook after edits.
- The evidence skill (`/herd:evidence`).
- The first verify records how many checks failed before the work.

## 0.1.0

- The evidence harness (`herd init`, `check`, `verify`, `status`, `done`), the Stop gate with a 3-block circuit breaker, and the run and criteria skills.
- Triage, Arbiter and Escalation modules, built test-first from EGM-reviewed designs.
