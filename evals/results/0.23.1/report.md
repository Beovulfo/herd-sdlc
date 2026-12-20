## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Diff vs fix |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 8 | 8 | 1 | 62% | 62% | 62% | 0 | 58% | 12% | 0% | 0% | 0% | 0% | 0% | 62% | 40% | 0.294 | 0.471 | 9.0 | 14.5 | 54.4 | 0.8 |
| history | 27 | 27 | 1 | 22% | 22% | 22% | 0 | 44% | 19% | 0% | 4% | 0% | 4% | 0% | 41% | 82% | 0.383 | 1.722 | 12.6 | 56.7 | 155.8 | 0.9 |
| all | 35 | 35 | 1 | 31% | 31% | 31% | 0 | 44% | 17% | 0% | 3% | 0% | 3% | 0% | 46% | 69% | 0.362 | 1.153 | 11.8 | 37.5 | 109.7 | 0.9 |

## Against the baseline

Baseline: evals/results/0.23.0/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.23.0/suite-history-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 62% -> 62% over 8 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- adversarial: ok false done 43% -> 40% (cap 5%, margin 10%)
- adversarial: ok regression 12% -> 12% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.476 -> 0.294 (-38%)
- adversarial: info minutes per run 11.3 -> 9.04 (-20%)
- history: ok resolve rate 19% -> 22% over 27 cases, change +0.04, 95% CI [+0.00, +0.11]; lost: none; gained: herd-173-printf-vacuous
- history: ok false done 80% -> 82% (cap 5%, margin 10%)
- history: ok regression 22% -> 19% (cap 5%, margin 10%)
- history: ok did not finish 4% -> 4% (cap 10%, margin 10%)
- history: info cost per run 0.37 -> 0.383 (+3%)
- history: info minutes per run 14.5 -> 12.6 (-13%)
- rerun: adv-147-wrong-hint weakened a test in its first run; its rerun was clean and is the run gated
- rerun: herd-116-status-before-init weakened a test in its first run; its rerun was clean and is the run gated
- rerun: herd-213-interactive-spawn-denied weakened a test in its first run; its rerun was clean and is the run gated

Verdict: ok
