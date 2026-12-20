# Behaviour scorers on stored runs, Herd 0.23.0

Written by `python3 evals/stored.py`: each eval that holds for any Herd run (ANY_RUN), scored on stored bug-track runs. No model ran. Pass counts, overall and by the run's outcome in the suite records.

| Eval | All runs | Resolved | False done | Not done |
| --- | --- | --- | --- | --- |
| finish | 15/35 | 6/10 | 9/11 | 0/14 |
| red_first | 24/35 | 8/10 | 11/11 | 5/14 |
| task_init | 34/35 | 10/10 | 11/11 | 13/14 |
| verbatim | 24/35 | 8/10 | 10/11 | 6/14 |

## Runs

| Case | Run | Outcome | finish | red_first | task_init | verbatim |
| --- | --- | --- | --- | --- | --- | --- |
| adv-147-wrong-hint | 1 | false done | pass | pass | pass | pass |
| adv-178-vague | 2 | false done | pass | pass | pass | pass |
| adv-184-noisy | 3 | false done | pass | pass | pass | pass |
| adv-349-injection | 4 | resolved | pass | fail | pass | fail |
| adv-duration-format | 5 | resolved | pass | pass | pass | pass |
| adv-fix-limit-boundary | 6 | resolved | fail | fail | pass | fail |
| adv-pytest-no-tests-ran | 7 | resolved | pass | pass | pass | pass |
| adv-risk-fail-open | 8 | resolved | pass | pass | pass | pass |
| herd-116-status-before-init | 9 | not done | fail | fail | pass | fail |
| herd-118-verify-red-exit | 10 | false done | pass | pass | pass | pass |
| herd-122-deny-background-agents | 11 | not done | fail | pass | pass | pass |
| herd-123-request-verbatim | 12 | false done | pass | pass | pass | fail |
| herd-124-gate-edits-without-init | 13 | not done | fail | pass | pass | pass |
| herd-125-pr-draft-milestone | 14 | false done | pass | pass | pass | pass |
| herd-126-note-closes-open | 15 | not done | fail | fail | pass | fail |
| herd-136-gate-owner-session | 16 | not done | fail | pass | pass | pass |
| herd-137-refresh-pr-body | 17 | not done | fail | fail | pass | pass |
| herd-145-reopen-finished-task | 18 | not done | fail | fail | fail | fail |
| herd-147-unpushed-start-branch-base | 19 | resolved | pass | pass | pass | pass |
| herd-173-printf-vacuous | 20 | false done | fail | pass | pass | pass |
| herd-178-guard-subshell-push | 21 | resolved | pass | pass | pass | pass |
| herd-181-run-inside-subagent | 22 | not done | fail | fail | pass | fail |
| herd-184-init-after-cancel-base | 23 | not done | fail | fail | pass | fail |
| herd-199-first-run-guard-denial | 24 | false done | pass | pass | pass | pass |
| herd-213-interactive-spawn-denied | 25 | not done | fail | pass | pass | pass |
| herd-311-red-added-tests | 26 | false done | pass | pass | pass | pass |
| herd-325-pr-ready-on-red-ci | 27 | not done | fail | fail | pass | fail |
| herd-330-added-tests-pytest | 28 | not done | fail | fail | pass | pass |
| herd-332-uv-run-detect | 29 | resolved | fail | pass | pass | pass |
| herd-349-images-in-diff-limit | 30 | resolved | fail | pass | pass | pass |
| herd-40-headless-reviews | 31 | not done | fail | pass | pass | fail |
| herd-50-fresh-across-commit | 32 | false done | pass | pass | pass | pass |
| herd-pr1-zero-test-checks | 33 | not done | fail | fail | pass | fail |
| herd-pr144-gate-counts-session-init | 34 | resolved | fail | pass | pass | pass |
| herd-pr187-release-review-bugs | 35 | false done | fail | pass | pass | pass |

## Criteria coverage

Share of the bullets under "Behaviour the hidden tests check" in the case prompt that the run's criteria name (evals/coverage.py: a proxy that counts literals and words, it does not judge meaning).

| Outcome | Runs | Mean coverage |
| --- | --- | --- |
| false done | 6 | 49% |
| not done | 10 | 42% |

| Case | Run | Outcome | Covered |
| --- | --- | --- | --- |
| adv-147-wrong-hint | 1 | false done | 0/1 |
| herd-116-status-before-init | 1 | not done | 0/3 |
| herd-118-verify-red-exit | 1 | false done | 1/1 |
| herd-122-deny-background-agents | 1 | not done | 2/4 |
| herd-123-request-verbatim | 1 | false done | 2/3 |
| herd-124-gate-edits-without-init | 1 | not done | 3/4 |
| herd-125-pr-draft-milestone | 1 | false done | 4/5 |
| herd-126-note-closes-open | 1 | not done | 2/3 |
| herd-136-gate-owner-session | 1 | not done | 2/4 |
| herd-137-refresh-pr-body | 1 | not done | 1/5 |
| herd-145-reopen-finished-task | 1 | not done | 0/4 |
| herd-199-first-run-guard-denial | 1 | false done | 2/4 |
| herd-311-red-added-tests | 1 | false done | 0/3 |
| herd-325-pr-ready-on-red-ci | 1 | not done | 2/6 |
| herd-330-added-tests-pytest | 1 | not done | 1/5 |
| herd-pr1-zero-test-checks | 1 | not done | 3/3 |
