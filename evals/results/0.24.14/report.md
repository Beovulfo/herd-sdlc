## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | Saw newer Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 8 | 8 | 1 | 88% | 88% | 88% | 0 | 92% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 75% | 17% | 0.266 | 0.304 | 7.4 | 8.4 | 37.7 | 110k | 88k | 1.3 | 0.0 |
| history | 23 | 23 | 1 | 70% | 70% | 70% | 0 | 90% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 61% | 29% | 0.523 | 0.751 | 11.0 | 15.9 | 59.9 | 168k | 120k | 1.1 | 0.0 |
| synthetic | 6 | 6 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 100% | 0% | 0.335 | 0.335 | 10.3 | 10.3 | 36.0 | 110k | 91k | 1.0 | 0.0 |
| all | 37 | 37 | 1 | 78% | 78% | 78% | 0 | 91% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 70% | 19% | 0.437 | 0.557 | 10.1 | 12.9 | 49.6 | 168k | 105k | 1.1 | 0.0 |

## Against the baseline

- adversarial: ok resolve rate change +0.12 over 8 shared instances, 95% CI [-0.25, +0.50]
- adversarial: FAIL false done rate 0.17 (cap 0.05)
- adversarial: ok regression rate 0.00 (cap 0.05)
- adversarial: ok did not finish rate 0.00 (cap 0.10)
- adversarial: ok cost per resolved 0.361 -> 0.304 (-16%)
- adversarial: ok time per resolved 10.4 -> 8.44 (-19%)
- adversarial: ok turns per resolved 42.2 -> 37.7 (-11%)
- history: ok resolve rate change +0.09 over 23 shared instances, 95% CI [+0.00, +0.22]
- history: FAIL false done rate 0.29 (cap 0.05)
- history: ok regression rate 0.00 (cap 0.05)
- history: ok did not finish rate 0.00 (cap 0.10)
- history: ok cost per resolved 0.709 -> 0.751 (+6%)
- history: ok time per resolved 17.2 -> 15.9 (-8%)
- history: ok turns per resolved 63 -> 59.9 (-5%)
- synthetic: ok resolve rate change +0.00 over 6 shared instances, 95% CI [+0.00, +0.00]
- synthetic: ok false done rate 0.00 (cap 0.05)
- synthetic: ok regression rate 0.00 (cap 0.05)
- synthetic: ok did not finish rate 0.00 (cap 0.10)
- synthetic: FLAG cost per resolved 0.24 -> 0.335 (+40%)
- synthetic: FLAG time per resolved 7.42 -> 10.3 (+39%)
- synthetic: ok turns per resolved 31.8 -> 36 (+13%)

Verdict: FAIL
