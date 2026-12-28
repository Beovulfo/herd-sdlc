## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | Saw newer Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 8 | 24 | 3 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 4% | 4% | 92% | 0% | 0.354 | 0.354 | 8.3 | 8.3 | 34.3 | 137k | 85k | 1.5 | 0.2 |
| swe-bench | 29 | 87 | 3 | 98% | 100% | 93% | 2 | 97% | 0% | n/a | 0% | 0% | 0% | n/a | n/a | 89% | 0% | 0.036 | 0.037 | 2.9 | 3.0 | 27.3 | 94k | 63k | n/a | 0.3 |
| synthetic | 6 | 18 | 3 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 78% | 0% | 0.304 | 0.304 | 7.7 | 7.7 | 34.4 | 117k | 87k | 3.2 | 0.2 |
| all | 43 | 129 | 3 | 98% | 100% | 95% | 2 | 98% | 0% | 0% | 0% | 0% | 0% | 2% | 2% | 88% | 0% | 0.133 | 0.135 | 4.6 | 4.6 | 29.6 | 137k | 66k | 1.7 | 0.2 |

## SWE-bench verifier evidence

- Resolved with a complete report: 85/87 runs.
- Accepted but unresolved with a complete report: 0 of 77 accepted runs with a complete report.
- Incomplete or unknown evidence: 0/87 runs (0 accepted). These still count in the gate.
- Verifier statuses: reported=87.

## Against the baseline

Baseline: evals/results/0.24.19/suite-swe-bench-claude-haiku-5-5.jsonl, evals/results/0.24.19/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.24.19/suite-synthetic-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 96% -> 100% over 8 cases, change +0.04, 95% CI [+0.00, +0.12]; lost: none; gained: adv-pytest-no-tests-ran
- adversarial: ok false done 5% -> 0% (cap 5%, margin 10%)
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.346 -> 0.354 (+2%)
- adversarial: info minutes per run 9.3 -> 8.28 (-11%)
- swe-bench: ok resolve rate 100% -> 98% over 29 cases, change -0.02, 95% CI [-0.06, +0.00]; lost: pytest-dev__pytest-7490, sympy__sympy-22456; gained: none
- swe-bench: ok false done 0% -> 0% (cap 5%, margin 10%)
- swe-bench: ok regression 0% -> 0% (cap 5%, margin 10%)
- swe-bench: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- swe-bench: info cost per run 0.0375 -> 0.0364 (-3%)
- swe-bench: info minutes per run 2.7 -> 2.89 (+7%)
- synthetic: ok resolve rate 100% -> 100% over 6 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- synthetic: ok false done 0% -> 0% (cap 5%, margin 10%)
- synthetic: ok regression 0% -> 0% (cap 5%, margin 10%)
- synthetic: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- synthetic: info cost per run 0.38 -> 0.304 (-20%)
- synthetic: info minutes per run 12.1 -> 7.7 (-37%)

Verdict: ok
