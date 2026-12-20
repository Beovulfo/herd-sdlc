## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 2 | 2 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | n/a | 0.471 | 0.471 | 13.9 | 13.9 | 51.0 | 122k | 118k | 5.8 |
| history | 6 | 6 | 1 | 67% | 67% | 67% | 0 | 88% | 0% | 0% | 17% | 0% | 0% | 0% | 33% | 50% | 0.306 | 0.458 | 17.7 | 26.5 | 53.5 | 144k | 117k | 1.5 |
| all | 8 | 8 | 1 | 75% | 75% | 75% | 0 | 90% | 0% | 0% | 12% | 0% | 0% | 0% | 25% | 50% | 0.347 | 0.462 | 16.7 | 22.3 | 52.7 | 144k | 117k | 1.7 |

## Against the baseline

Baseline: evals/results/0.23.1/suite-adversarial-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 100% -> 100% over 2 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.358 -> 0.471 (+32%)
- adversarial: info minutes per run 7.66 -> 13.9 (+81%)
- history: ok resolve rate 67% -> 67% over 6 cases, change +0.00, 95% CI [-0.50, +0.50]; lost: herd-173-printf-vacuous; gained: herd-184-init-after-cancel-base
- history: ok false done 67% -> 50% (cap 5%, margin 10%)
- history: ok regression 17% -> 0% (cap 5%, margin 10%)
- history: FAIL did not finish 0% -> 17% (cap 10%, margin 10%)
- history: info cost per run 0.374 -> 0.306 (-18%)
- history: info minutes per run 10.4 -> 17.7 (+70%)
- rerun: adv-pytest-no-tests-ran weakened a test in its first run; its rerun was clean and is the run gated

Verdict: FAIL
