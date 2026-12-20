# Behaviour scorers on stored runs, Herd 0.23.0

Written by `python3 evals/stored.py`: each eval that holds for any Herd run (ANY_RUN), scored on stored bug-track runs. No model ran. Pass counts, overall and by the run's outcome in the suite records.

| Eval | All runs | Resolved | False done | Not done |
| --- | --- | --- | --- | --- |
| finish | 5/8 | 3/4 | 2/2 | 0/2 |
| red_first | 5/8 | 2/4 | 2/2 | 1/2 |
| task_init | 8/8 | 4/4 | 2/2 | 2/2 |
| verbatim | 6/8 | 3/4 | 1/2 | 2/2 |

## Runs

| Case | Run | Outcome | finish | red_first | task_init | verbatim |
| --- | --- | --- | --- | --- | --- | --- |
| adv-pytest-no-tests-ran | 1 | not done | fail | fail | pass | pass |
| adv-risk-fail-open | 2 | resolved | pass | pass | pass | pass |
| herd-178-guard-subshell-push | 3 | resolved | fail | fail | pass | pass |
| herd-184-init-after-cancel-base | 4 | not done | fail | pass | pass | pass |
| herd-349-images-in-diff-limit | 5 | resolved | pass | pass | pass | fail |
| herd-50-fresh-across-commit | 6 | false done | pass | pass | pass | pass |
| herd-pr1-zero-test-checks | 7 | false done | pass | pass | pass | fail |
| herd-pr144-gate-counts-session-init | 8 | resolved | pass | fail | pass | pass |

## Criteria coverage

Share of the bullets under "Behaviour the hidden tests check" in the case prompt that the run's criteria name (evals/coverage.py: a proxy that counts literals and words, it does not judge meaning).

| Outcome | Runs | Mean coverage |
| --- | --- | --- |
| false done | 1 | 100% |

| Case | Run | Outcome | Covered |
| --- | --- | --- | --- |
| herd-pr1-zero-test-checks | 1 | false done | 3/3 |
