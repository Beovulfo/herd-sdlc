## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Review completed | Review current | Gold overlap | Mixed Herd | Saw newer Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 2 | 2 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 100% | 100% | 0% | 0% | 0% | 100% | 0% | 0.272 | 0.272 | 6.0 | 6.0 | 33.0 | 79k | 78k | 4.5 | 0.0 |
| history | 6 | 6 | 1 | 83% | 83% | 83% | 0 | 94% | 0% | 0% | 0% | 0% | 0% | 100% | 100% | 0% | 0% | 0% | 83% | 0% | 0.313 | 0.376 | 8.0 | 9.6 | 39.4 | 139k | 79k | 3.4 | 0.0 |
| all | 8 | 8 | 1 | 88% | 88% | 88% | 0 | 95% | 0% | 0% | 0% | 0% | 0% | 100% | 100% | 0% | 0% | 0% | 88% | 0% | 0.303 | 0.346 | 7.5 | 8.6 | 37.6 | 139k | 78k | 3.4 | 0.0 |

## Against the baseline

Baseline: evals/results/0.24.19/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.24.19/suite-synthetic-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 83% -> 100% over 2 cases, change +0.17, 95% CI [+0.00, +0.33]; lost: none; gained: adv-pytest-no-tests-ran
- adversarial: ok false done 17% -> 0% (cap 5%, margin 10%)
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.399 -> 0.272 (-32%)
- adversarial: info minutes per run 10.3 -> 5.96 (-42%)
- history: no baseline records for these cases

Verdict: ok
