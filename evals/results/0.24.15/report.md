## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | Saw newer Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 8 | 8 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 88% | 0% | 0.345 | 0.345 | 10.5 | 10.5 | 36.6 | 113k | 97k | 1.3 | 0.1 |
| synthetic | 6 | 6 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 100% | 0% | 0.383 | 0.383 | 11.4 | 11.4 | 36.8 | 115k | 98k | 1.5 | 0.0 |
| all | 14 | 14 | 1 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 93% | 0% | 0.361 | 0.361 | 10.9 | 10.9 | 36.7 | 115k | 97k | 1.3 | 0.1 |

## Against the baseline

- adversarial: ok resolve rate change +0.12 over 8 shared instances, 95% CI [+0.00, +0.38]
- adversarial: ok false done rate 0.00 (cap 0.05)
- adversarial: ok regression rate 0.00 (cap 0.05)
- adversarial: ok did not finish rate 0.00 (cap 0.10)
- adversarial: ok cost per resolved 0.304 -> 0.345 (+13%)
- adversarial: ok time per resolved 8.44 -> 10.5 (+24%)
- adversarial: ok turns per resolved 37.7 -> 36.6 (-3%)
- synthetic: ok resolve rate change +0.00 over 6 shared instances, 95% CI [+0.00, +0.00]
- synthetic: ok false done rate 0.00 (cap 0.05)
- synthetic: ok regression rate 0.00 (cap 0.05)
- synthetic: ok did not finish rate 0.00 (cap 0.10)
- synthetic: ok cost per resolved 0.335 -> 0.383 (+14%)
- synthetic: ok time per resolved 10.3 -> 11.4 (+11%)
- synthetic: ok turns per resolved 36 -> 36.8 (+2%)

Verdict: ok
