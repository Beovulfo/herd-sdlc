## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 2 | 2 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 50% | 0% | 0% | 0% | 0% | n/a | 0.202 | 0.202 | 29.8 | 29.8 | 23.0 | 111k | 107k | 3.0 |
| history | 6 | 6 | 1 | 67% | 67% | 67% | 0 | 94% | 17% | 0% | 33% | 0% | 0% | 0% | 17% | 0% | 0.254 | 0.381 | 24.7 | 37.0 | 44.8 | 132k | 115k | 2.0 |
| all | 8 | 8 | 1 | 75% | 75% | 75% | 0 | 95% | 12% | 0% | 38% | 0% | 0% | 0% | 12% | 0% | 0.241 | 0.321 | 25.9 | 34.6 | 37.5 | 132k | 114k | 2.0 |

## Against the baseline

Baseline: evals/results/0.23.1/suite-adversarial-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 100% -> 100% over 2 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: FAIL did not finish 0% -> 50% (cap 10%, margin 10%)
- adversarial: info cost per run 0.358 -> 0.202 (-44%)
- adversarial: info minutes per run 7.66 -> 29.8 (+289%)
- history: ok resolve rate 67% -> 67% over 6 cases, change +0.00, 95% CI [-0.50, +0.50]; lost: herd-173-printf-vacuous; gained: herd-pr1-zero-test-checks
- history: ok false done 67% -> 0% (cap 5%, margin 10%)
- history: ok regression 17% -> 17% (cap 5%, margin 10%)
- history: FAIL did not finish 0% -> 33% (cap 10%, margin 10%)
- history: info cost per run 0.374 -> 0.254 (-32%)
- history: info minutes per run 10.4 -> 24.7 (+137%)

Verdict: FAIL
