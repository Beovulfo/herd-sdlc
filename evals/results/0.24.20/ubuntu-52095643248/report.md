## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | Saw newer Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 8 | 24 | 3 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 4% | 0% | 92% | 0% | 0.336 | 0.336 | 6.6 | 6.6 | 30.5 | 140k | 71k | 1.9 | 0.0 |
| swe-bench | 29 | 87 | 3 | 62% | 86% | 34% | 15 | 61% | 5% | n/a | 0% | 0% | 0% | n/a | n/a | 48% | 7% | 0.023 | 0.038 | 1.8 | 2.9 | 31.3 | 91k | 56k | n/a | 0.2 |
| synthetic | 6 | 18 | 3 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 94% | 0% | 0.278 | 0.278 | 6.1 | 6.1 | 28.2 | 102k | 77k | 2.5 | 0.0 |
| all | 43 | 129 | 3 | 74% | 91% | 56% | 15 | 78% | 3% | 0% | 0% | 0% | 0% | 2% | 0% | 63% | 4% | 0.117 | 0.157 | 3.3 | 4.4 | 30.5 | 140k | 63k | 2.0 | 0.1 |

## Against the baseline

Baseline: evals/results/0.24.19/suite-swe-bench-claude-haiku-5-5.jsonl, evals/results/0.24.19/suite-adversarial-claude-haiku-5-5.jsonl, evals/results/0.24.19/suite-synthetic-claude-haiku-5-5.jsonl

- adversarial: ok resolve rate 96% -> 100% over 8 cases, change +0.04, 95% CI [+0.00, +0.12]; lost: none; gained: adv-pytest-no-tests-ran
- adversarial: ok false done 5% -> 0% (cap 5%, margin 10%)
- adversarial: ok regression 0% -> 0% (cap 5%, margin 10%)
- adversarial: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- adversarial: info cost per run 0.346 -> 0.336 (-3%)
- adversarial: info minutes per run 9.3 -> 6.58 (-29%)
- swe-bench: FAIL resolve rate 100% -> 62% over 29 cases, change -0.38, 95% CI [-0.51, -0.25]; lost: pytest-dev__pytest-10081, pytest-dev__pytest-5262, pytest-dev__pytest-5631, pytest-dev__pytest-5809, pytest-dev__pytest-7236, pytest-dev__pytest-7324, pytest-dev__pytest-7571, pytest-dev__pytest-7982, pytest-dev__pytest-8399, sphinx-doc__sphinx-8595, sympy__sympy-13372, sympy__sympy-13647, sympy__sympy-16766, sympy__sympy-18189, sympy__sympy-19637, sympy__sympy-22456, sympy__sympy-23262, sympy__sympy-23534, sympy__sympy-24539; gained: none
- swe-bench: ok false done 0% -> 7% (cap 5%, margin 10%)
- swe-bench: ok regression 0% -> 5% (cap 5%, margin 10%)
- swe-bench: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- swe-bench: info cost per run 0.0375 -> 0.0233 (-38%)
- swe-bench: info minutes per run 2.7 -> 1.81 (-33%)
- synthetic: ok resolve rate 100% -> 100% over 6 cases, change +0.00, 95% CI [+0.00, +0.00]; lost: none; gained: none
- synthetic: ok false done 0% -> 0% (cap 5%, margin 10%)
- synthetic: ok regression 0% -> 0% (cap 5%, margin 10%)
- synthetic: ok did not finish 0% -> 0% (cap 10%, margin 10%)
- synthetic: info cost per run 0.38 -> 0.278 (-27%)
- synthetic: info minutes per run 12.1 -> 6.06 (-50%)

Verdict: FAIL
