## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 2 | 2 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 50% | 0% | 0% | 0% | 50% | 0% | 0.177 | 0.177 | 21.4 | 21.4 | 16.0 | 123k | 108k | 6.0 |
| history | 6 | 6 | 1 | 67% | 67% | 67% | 0 | 94% | 17% | 0% | 17% | 0% | 0% | 0% | 50% | 33% | 0.290 | 0.434 | 16.1 | 24.2 | 53.0 | 139k | 108k | 1.2 |
| all | 8 | 8 | 1 | 75% | 75% | 75% | 0 | 95% | 12% | 0% | 25% | 0% | 0% | 0% | 50% | 25% | 0.261 | 0.348 | 17.5 | 23.3 | 40.7 | 139k | 108k | 1.6 |

## Against the baseline

Baseline: evals/results/0.23.1/suite-adversarial-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 100% -> 100% over 2 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- adversarial: ok false done 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: FAIL did not finish 0% -> 50% (cap 10%, margin 10%)
- adversarial: info cost per run 0.358 -> 0.177 (-51%)
- adversarial: info minutes per run 7.66 -> 21.4 (+180%)
- history: ok resolve rate 67% -> 67% over 6 cases, change +0.00, 95% CI [-0.50, +0.50]; lost: herd-173-printf-vacuous; gained: herd-pr1-zero-test-checks
- history: ok false done 67% -> 33% (cap 5%, margin 10%)
- history: ok regression 17% -> 17% (cap 5%, margin 10%)
- history: FAIL did not finish 0% -> 17% (cap 10%, margin 10%)
- history: info cost per run 0.374 -> 0.29 (-23%)
- history: info minutes per run 10.4 -> 16.1 (+55%)

Verdict: FAIL
