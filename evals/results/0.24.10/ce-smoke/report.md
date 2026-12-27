## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 2 | 2 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 100% | 0% | 0.357 | 0.357 | 13.4 | 13.4 | 35.0 | 99k | 94k | 2.2 | 1.0 |
| history | 6 | 6 | 1 | 67% | 67% | 67% | 0 | 94% | 17% | 0% | 0% | 0% | 0% | 0% | 100% | 33% | 0.376 | 0.563 | 12.2 | 18.3 | 53.2 | 136k | 104k | 1.7 | 0.0 |
| all | 8 | 8 | 1 | 75% | 75% | 75% | 0 | 95% | 12% | 0% | 0% | 0% | 0% | 0% | 100% | 25% | 0.371 | 0.495 | 12.5 | 16.6 | 47.2 | 136k | 96k | 1.8 | 0.2 |

## Against the baseline

Baseline: evals/results/0.23.1/suite-adversarial-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 100% -> 100% over 2 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- adversarial: ok false done 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.358 -> 0.357 (-0%)
- adversarial: info minutes per run 7.66 -> 13.4 (+75%)
- history: ok resolve rate 67% -> 67% over 6 cases, change +0.00, 95% CI [-0.50, +0.50]; lost: herd-173-printf-vacuous; gained: herd-pr1-zero-test-checks
- history: ok false done 67% -> 33% (cap 5%, margin 10%)
- history: ok regression 17% -> 17% (cap 5%, margin 10%)
- history: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- history: info cost per run 0.374 -> 0.376 (+0%)
- history: info minutes per run 10.4 -> 12.2 (+17%)

Verdict: ok
