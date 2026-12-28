## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Review completed | Review current | Gold overlap | Mixed Herd | Saw newer Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 2 | 2 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 100% | 100% | 0% | 0% | 0% | 100% | 0% | 0.290 | 0.290 | 7.3 | 7.3 | 35.0 | 80k | 80k | 6.5 | 0.0 |
| history | 6 | 6 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 100% | 100% | 0% | 0% | 0% | 67% | 0% | 0.309 | 0.309 | 7.0 | 7.0 | 29.3 | 124k | 83k | 2.0 | 0.2 |
| all | 8 | 8 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 100% | 100% | 0% | 0% | 0% | 75% | 0% | 0.304 | 0.304 | 7.0 | 7.0 | 30.8 | 124k | 81k | 2.4 | 0.1 |

## Against the baseline

Baseline: evals/results/0.24.19/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.24.19/suite-synthetic-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 83% -> 100% over 2 cases, change +0.17, 95% CI [+0.00, +0.33]; lost: none; gained: adv-pytest-no-tests-ran
- adversarial: ok false done 17% -> 0% (cap 5%, margin 10%)
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.399 -> 0.29 (-27%)
- adversarial: info minutes per run 10.3 -> 7.3 (-29%)
- history: no baseline records for these cases

Verdict: ok
