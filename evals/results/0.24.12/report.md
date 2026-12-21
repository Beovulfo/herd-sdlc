## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 8 | 8 | 1 | 75% | 75% | 75% | 0 | 75% | 0% | 0% | 0% | 0% | 0% | 0% | 62% | 20% | 0.271 | 0.361 | 7.8 | 10.4 | 42.2 | 111k | 94k | 1.1 | 0.0 |
| history | 23 | 23 | 1 | 61% | 61% | 61% | 0 | 91% | 4% | 0% | 0% | 0% | 0% | 0% | 61% | 29% | 0.432 | 0.709 | 10.4 | 17.2 | 63.0 | 178k | 111k | 1.1 | 0.0 |
| synthetic | 6 | 6 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 33% | 0% | 0.240 | 0.240 | 7.4 | 7.4 | 31.8 | 120k | 99k | 1.0 | 0.0 |
| all | 37 | 37 | 1 | 70% | 70% | 70% | 0 | 91% | 3% | 0% | 0% | 0% | 0% | 0% | 57% | 24% | 0.366 | 0.520 | 9.4 | 13.4 | 51.0 | 178k | 106k | 1.0 | 0.0 |

## Against the baseline

Baseline: evals/results/0.23.1/suite-adversarial-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 71% -> 75% over 7 cases, change +0.14, 95% CI [-0.29, +0.57]; lost: adv-pytest-no-tests-ran; gained: adv-147-wrong-hint, adv-184-noisy
- adversarial: ok false done 25% -> 20% (cap 5%, margin 10%)
- adversarial: ok regression 25% -> 0% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.311 -> 0.271 (-13%)
- adversarial: info minutes per run 9.72 -> 7.82 (-20%)
- history: ok resolve rate 26% -> 61% over 23 cases, change +0.35, 95% CI [+0.09, +0.61]; lost: herd-147-unpushed-start-branch-base, herd-173-printf-vacuous; gained: herd-116-status-before-init, herd-118-verify-red-exit, herd-122-deny-background-agents, herd-124-gate-edits-without-init, herd-136-gate-owner-session, herd-145-reopen-finished-task, herd-184-init-after-cancel-base, herd-311-red-added-tests, herd-325-pr-ready-on-red-ci, herd-pr1-zero-test-checks
- history: ok false done 78% -> 29% (cap 5%, margin 10%)
- history: ok regression 17% -> 4% (cap 5%, margin 10%)
- history: ok did not finish 4% -> 0% (cap 10%, margin 10%)
- history: info cost per run 0.385 -> 0.432 (+12%)
- history: info minutes per run 12.2 -> 10.4 (-14%)
- synthetic: no baseline records for these cases

Verdict: ok
