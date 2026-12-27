## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 2 | 2 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 50% | 0% | 0.316 | 0.316 | 7.8 | 7.8 | 23.0 | 88k | 83k | 1.8 | 0.0 |
| history | 6 | 6 | 1 | 83% | 83% | 83% | 0 | 100% | 17% | 0% | 0% | 0% | 0% | 0% | 83% | 20% | 0.360 | 0.432 | 9.6 | 11.6 | 43.8 | 154k | 114k | 1.3 | 0.0 |
| all | 8 | 8 | 1 | 88% | 88% | 88% | 0 | 100% | 12% | 0% | 0% | 0% | 0% | 0% | 75% | 17% | 0.349 | 0.399 | 9.2 | 10.5 | 37.9 | 154k | 102k | 1.5 | 0.0 |

## Against the baseline

Baseline: evals/results/0.23.1/suite-adversarial-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 100% -> 100% over 2 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- adversarial: ok false done 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.358 -> 0.316 (-12%)
- adversarial: info minutes per run 7.66 -> 7.78 (+2%)
- history: ok resolve rate 67% -> 83% over 6 cases, change +0.17, 95% CI [+0.00, +0.50]; lost: none; gained: herd-pr1-zero-test-checks
- history: ok false done 67% -> 20% (cap 5%, margin 10%)
- history: ok regression 17% -> 17% (cap 5%, margin 10%)
- history: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- history: info cost per run 0.374 -> 0.36 (-4%)
- history: info minutes per run 10.4 -> 9.64 (-7%)

Verdict: ok
