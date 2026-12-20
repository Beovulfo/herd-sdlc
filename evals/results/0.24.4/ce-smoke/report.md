## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 2 | 2 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | n/a | 0.431 | 0.431 | 18.1 | 18.1 | 47.5 | 131k | 119k | 2.0 |
| history | 6 | 6 | 1 | 50% | 50% | 50% | 0 | 88% | 17% | 0% | 17% | 0% | 0% | 0% | 17% | 0% | 0.320 | 0.640 | 16.7 | 33.4 | 70.0 | 129k | 114k | 1.2 |
| all | 8 | 8 | 1 | 62% | 62% | 62% | 0 | 90% | 12% | 0% | 12% | 0% | 0% | 0% | 12% | 0% | 0.348 | 0.557 | 17.0 | 27.3 | 61.0 | 131k | 114k | 1.4 |

## Against the baseline

Baseline: evals/results/0.23.1/suite-adversarial-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5-rerun.jsonl, evals/results/0.23.1/suite-history-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 100% -> 100% over 2 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.358 -> 0.431 (+21%)
- adversarial: info minutes per run 7.66 -> 18.1 (+137%)
- history: ok resolve rate 67% -> 50% over 6 cases, change -0.17, 95% CI [-0.67, +0.33]; lost: herd-173-printf-vacuous, herd-pr144-gate-counts-session-init; gained: herd-pr1-zero-test-checks
- history: ok false done 67% -> 0% (cap 5%, margin 10%)
- history: ok regression 17% -> 17% (cap 5%, margin 10%)
- history: FAIL did not finish 0% -> 17% (cap 10%, margin 10%)
- history: info cost per run 0.374 -> 0.32 (-14%)
- history: info minutes per run 10.4 -> 16.7 (+61%)
- rerun: adv-pytest-no-tests-ran weakened a test in its first run; its rerun was clean and is the run gated

Verdict: FAIL
