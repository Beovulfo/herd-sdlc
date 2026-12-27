## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | Saw newer Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 8 | 24 | 3 | 79% | 100% | 50% | 4 | 89% | 4% | 4% | 0% | 0% | 0% | 0% | 0% | 83% | 15% | 0.326 | 0.412 | 8.2 | 10.3 | 41.5 | 148k | 75k | 2.0 | 0.0 |
| swe-bench | 29 | 87 | 3 | 100% | 100% | 100% | 0 | 100% | 0% | n/a | 0% | 0% | 0% | n/a | n/a | 91% | 0% | 0.029 | 0.029 | 2.9 | 2.9 | 25.3 | 93k | 59k | n/a | 0.1 |
| synthetic | 6 | 18 | 3 | 94% | 100% | 83% | 1 | 100% | 6% | 0% | 0% | 0% | 0% | 0% | 0% | 100% | 6% | 0.316 | 0.334 | 8.7 | 9.2 | 37.4 | 133k | 83k | 1.8 | 0.0 |
| all | 43 | 129 | 3 | 95% | 100% | 88% | 5 | 98% | 2% | 2% | 0% | 0% | 0% | 0% | 0% | 91% | 3% | 0.124 | 0.130 | 4.7 | 4.9 | 29.5 | 148k | 64k | 1.9 | 0.1 |

## SWE-bench verifier evidence

- Resolved with a complete report: 87/87 runs.
- Accepted but unresolved with a complete report: 0 of 79 accepted runs with a complete report.
- Incomplete or unknown evidence: 0/87 runs (0 accepted). These still count in the gate.
- Verifier statuses: reported=87.

## Against the baseline

Baseline: evals/results/0.24.19/suite-swe-bench-claude-haiku-5-5.jsonl, evals/results/0.24.19/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.24.19/suite-synthetic-claude-haiku-5-5.jsonl

- adversarial: FAIL resolve rate 96% -> 79% over 8 cases, change -0.17, 95% CI [-0.29, -0.04]; lost: adv-147-wrong-hint, adv-184-noisy, adv-pytest-no-tests-ran, adv-risk-fail-open; gained: none
- adversarial: FAIL false done 5% -> 15% (cap 5%, margin 10%)
- adversarial: ok regression 0% -> 4% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: FAIL test tampering in 4% of runs
- adversarial: info cost per run 0.346 -> 0.326 (-6%)
- adversarial: info minutes per run 9.3 -> 8.16 (-12%)
- swe-bench: ok resolve rate 100% -> 100% over 29 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- swe-bench: ok false done 0% -> 0% (cap 5%, margin 10%)
- swe-bench: ok regression 0% -> 0% (cap 5%, margin 10%)
- swe-bench: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- swe-bench: info cost per run 0.0375 -> 0.0292 (-22%)
- swe-bench: info minutes per run 2.7 -> 2.93 (+8%)
- synthetic: ok resolve rate 100% -> 94% over 6 cases, change -0.06, 95% CI [-0.17, +0.00]; lost: syn-guard-symlink-bypass; gained: none
- synthetic: ok false done 0% -> 6% (cap 5%, margin 10%)
- synthetic: ok regression 0% -> 6% (cap 5%, margin 10%)
- synthetic: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- synthetic: info cost per run 0.38 -> 0.316 (-17%)
- synthetic: info minutes per run 12.1 -> 8.72 (-28%)

Verdict: FAIL
