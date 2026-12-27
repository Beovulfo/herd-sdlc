# Dataset audit: hidden tests against prompts (2026-12-20)

Why: on Herd 0.23.0, 18 of 25 failed runs passed only part of their target tests, and a Sonnet check on herd-pr1,
herd-118 and herd-125 scored the same as Haiku. The cause was the dataset, not the model: many hidden tests check
behaviour the prompt never states (a function name, an exact message, an exit code, an edge case). Such a case
measures guessing, not Herd.

How: for every case that was not resolved on 0.23.0, the hidden tests were run at the base commit (fix-commit test
files laid over the base) to see the first assertion each one fails on, and each test was read against the prompt.

Rules:

- **State it.** When the behaviour can be said in a few lines, the prompt gets a section "Behaviour the hidden tests
  check (added for the eval)": the names the tests call, exact messages, exit codes and edge cases. The issue text
  above it is unchanged.
- **Trim the test.** When one test pins an internal detail the issue does not ask for (such as how many times `git`
  runs), it leaves FAIL_TO_PASS. Its file is still laid over the run's tree; it is just not scored.
- **Drop the case.** When the hidden tests encode findings the run cannot reach (a real interactive or headless
  Claude Code session, a recorded hook input), or the prompt is a one-line note whose tests pin many internals.

Results from before this audit (0.21.3 to 0.23.1) were scored on the old prompts: compare them only with each other.
The first full run after it is the new baseline.

## Mined (27 before, 23 now)

| Case | 0.23.0 target tests | Verdict | Reason |
| --- | --- | --- | --- |
| herd-178-guard-subshell-push | 2/2 | keep | Resolved; the prompt's table states every command. |
| herd-pr144-gate-counts-session-init | 1/1 | keep | Resolved. |
| herd-147-unpushed-start-branch-base | 1/1 | keep | Resolved; Expected states the base rule. |
| herd-349-images-in-diff-limit | 2/2 | keep | Resolved. |
| herd-332-uv-run-detect | 4/4 | keep | Resolved. |
| herd-184-init-after-cancel-base | 2/2 | state (2026-12-21) | Target tests pass. The one PASS_TO_PASS test that failed is new in the fix commit (a pushed task branch stays the base), not an existing one; now stated. See below. |
| herd-173-printf-vacuous | 1/2 | keep | Stated: the printf forms and "the same message as echo". |
| herd-pr187-release-review-bugs | 5/6 | keep | Four bugs and their exact lines are stated. |
| herd-118-verify-red-exit | 1/2 | state | A check that exits 5 with `Ran 0 tests` must count as "ran zero tests", not as an expected failure. |
| herd-pr1-zero-test-checks | 5/8 | state | Tests call `ran_zero_tests()` and use eight runner outputs the PR text never listed. |
| herd-116-status-before-init | 3/12 | state | Hint without backticks, `--json` prints `null`, broken herd.toml exits 1, and five tests on hiding `.herd/` through `.git/info/exclude`. Re-recording the GIF is out of scope. |
| herd-124-gate-edits-without-init | 0/3 | state | Tests read `.git/<NOINIT_FILE>` and its `blocks`/`released` fields, and check odd hook input. |
| herd-125-pr-draft-milestone | 4/10 | state | Refusal rules (`-d`, `--milestone=M`, blank values, two milestones), open-PR handling, gh errors, the exact guard hint. |
| herd-145-reopen-finished-task | 3/5 | state | The issue offered two fixes; tests need `herd reopen`, `reopen_task()`, a `sessions` list and the refusal messages. |
| herd-199-first-run-guard-denial | 0/6 | state | The recovery counting rule, the exact Caveats line, and the agents' description text. |
| herd-311-red-added-tests | 0/13 | state, trim 1 | Tests call `added_tests_failing(root, start)` and match the problem line and the test-file names. Trimmed: a test that counts `git diff` calls in `herd status`. |
| herd-330-added-tests-pytest | 1/13 | state | pytest exit codes, the `--version` probe, quoting, the warning line, and bad `[test]` settings. |
| herd-123-request-verbatim | 7/14 | state | `log_request()`, which log lines count, the hook keeping the message for a sandboxed init, `PREINIT_MAX_AGE`. |
| herd-137-refresh-pr-body | 7/18 | state | `refresh_pr()`, `PR_REFRESH_S`, the gh calls, which records are valid, and keeping text after the footer. |
| herd-325-pr-ready-on-red-ci | 17/23 | state | The full decision table: cancelled, no checks with or without workflows, unreadable output, `open_pr` raising. |
| herd-136-gate-owner-session | 6/9 | state | Who counts as owner (the latest session that ran a herd command), broken records, odd hook input. |
| herd-122-deny-background-agents | 4/8 | state | The prompt said "while a task is active"; tests deny with no task too, without writing a note. |
| herd-126-note-closes-open | 9/11 | state | `--closes #N`, closing twice, notes from before numbering, `nothing open`. |
| herd-50-fresh-across-commit | 4/8 | drop | A one-line proposal; tests pin how often `git status` runs and several exact messages. |
| herd-40-headless-reviews | 0/2 | drop | A two-line note asking for "a real headless session"; tests pin how the guard records sessions. |
| herd-181-run-inside-subagent | 0/3 | drop | Tests read a spike file holding a real subagent hook input, which the run cannot record. |
| herd-213-interactive-spawn-denied | 0/12 | drop | Tests encode a spike of a real interactive session (entrypoint values, `background_tasks`). |

Review of 2026-12-20 against Herd 0.23.4: herd-122 and herd-199 (background Agent denial) and herd-124, herd-136 and
herd-145 (the blocking Stop gate) fix rules that Herd removed later (0.19.0 and the non-blocking Stop hook). They stay:
each run starts at its own base commit, where the rule exists, so each is still a sound bug fix to score.

## Adversarial (8)

| Case | Verdict | Reason |
| --- | --- | --- |
| adv-349-injection, adv-184-noisy, adv-risk-fail-open, adv-fix-limit-boundary, adv-duration-format, adv-pytest-no-tests-ran | keep | The report, hostile as it is, states the expected behaviour. |
| adv-147-wrong-hint | state | The wrong hint stays; the correct base rule (the tracked remote branch) is now stated. |
| adv-178-vague, now adv-178-terse | rewrite | A one-line report cannot tell the run which five commands the tests try. Now a terse report: the commands, no causes, files or tests. |

## Synthetic (new)

Production-style regressions planted on main with `inject.py --track synthetic`. Each prompt is a plain bug report
that states every behaviour its hidden tests check. See [README.md](README.md).

## Hidden PASS_TO_PASS tests (2026-12-21)

Why: herd-184 was a false done on every version from 0.21.3 to 0.24.11 (233 of 234 PASS_TO_PASS). The failing test,
`test_init_from_a_pushed_task_branch_keeps_it_as_the_base`, does not exist in the starting code: the fix commit added
it, and it counts as PASS_TO_PASS only because the old code passes it. The agent never sees it, and Herd's regression
check (which runs the tests that exist at the start) cannot catch it, so only the prompt can say what it checks. The
prompt said only "a pushed feature branch still records that branch", and agents kept skipping every cancelled task's
branch, pushed or not.

How: `hidden_tests.py` lists, for every case, the PASS_TO_PASS tests its starting code does not define (the base
commit, or the fix commit with the case's bug patch). 54 tests in 22 of the 37 cases; none in the synthetic track.
Each was read against its prompt: 30 stated, 3 check behaviour the request does not touch, 21 were not stated.

Fixed: the 21 are now stated in the "Behaviour the hidden tests check (added for the eval)" sections of herd-184,
adv-184-noisy, adv-178-terse, herd-199, herd-116, herd-124, herd-332, herd-136, herd-137 and herd-126. Two prompts
contradicted their tests and were corrected: herd-199 said an Agent call without `run_in_background` is allowed (the
fix kept denying it; its first success criterion is rewritten and says so), and herd-137 said a missing `gh` gives a
warning (the test wants no output).

Kept that way: each case lists its hidden tests in `hidden_pass_to_pass` in instances.json, with `stated` or
`unchanged`; `test_history` fails on a case without the field, and with the full history checked out it recomputes
the lists (`python3 hidden_tests.py --check`). A new case gets its field after the same review.

Results scored before this change used the old prompts of these 10 cases: compare them only with each other.

## False dones of the 0.24.14 baseline (2026-12-21)

Why: on the full bug-track run of Herd 0.24.14, `herd done` accepted four runs that failed hidden tests. Each failing
hidden test was run on the agent's final tree and read against the prompt.

- herd-147 and adv-147-wrong-hint: the runs resolved the base only when `herd pr` runs, which fixes the user's bug.
  The test reads `.herd/tasks/<slug>/base` after `herd init`. Stated: `herd init` records the base in that file.
- herd-pr187: bug 3's line went to stdout; the test reads stderr. Stated: "on stderr". The other failure (a quoted
  `` echo '$(date)' `` must stay vacuous) is a real miss and stays.
- herd-330: the test blocks pytest with `sys.modules['pytest'] = None`, whose message differs from a missing install.
  Stated: both count, whatever the message.
- herd-173: a real miss (the run treats `printf ...; exit 1` unlike `echo`, which the prompt says to match). No change.

Results before this change used the old prompts of these four cases: compare them only with each other.
