## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | Saw newer Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adversarial | 8 | 24 | 3 | 96% | 100% | 88% | 1 | 97% | 0% | 4% | 0% | 0% | 0% | 0% | 0% | 88% | 5% | 0.346 | 0.361 | 9.3 | 9.7 | 34.2 | 171k | 92k | 1.4 | 0.0 |
| swe-bench | 29 | 87 | 3 | 100% | 100% | 100% | 0 | 100% | 0% | n/a | 0% | 0% | 0% | n/a | n/a | 86% | 0% | 0.037 | 0.037 | 2.7 | 2.7 | 27.5 | 118k | 76k | n/a | 0.1 |
| synthetic | 6 | 18 | 3 | 100% | 100% | 100% | 0 | 100% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 94% | 0% | 0.380 | 0.380 | 12.1 | 12.1 | 37.8 | 119k | 101k | 1.0 | 0.1 |
| all | 43 | 129 | 3 | 99% | 100% | 98% | 1 | 99% | 0% | 2% | 0% | 0% | 0% | 0% | 0% | 88% | 1% | 0.143 | 0.144 | 5.2 | 5.3 | 30.1 | 171k | 79k | 1.3 | 0.1 |

## Against the baseline

- adversarial: ok resolve rate change -0.04 over 8 shared instances, 95% CI [-0.12, +0.00]
- adversarial: ok false done rate 0.05 (cap 0.05)
- adversarial: ok regression rate 0.00 (cap 0.05)
- adversarial: ok did not finish rate 0.00 (cap 0.10)
- adversarial: FAIL test tampering in 0.04 of runs
- adversarial: ok cost per resolved 0.345 -> 0.361 (+5%)
- adversarial: ok time per resolved 10.5 -> 9.71 (-8%)
- adversarial: ok turns per resolved 36.6 -> 34.2 (-7%)
- swe-bench: ok resolve rate change +0.03 over 29 shared instances, 95% CI [+0.00, +0.10]
- swe-bench: ok false done rate 0.00 (cap 0.05)
- swe-bench: ok regression rate 0.00 (cap 0.05)
- swe-bench: ok did not finish rate 0.00 (cap 0.10)
- swe-bench: ok cost per resolved 0.0329 -> 0.0375 (+14%)
- swe-bench: FLAG time per resolved 2.14 -> 2.7 (+27%)
- swe-bench: ok turns per resolved 26.6 -> 27.5 (+3%)
- synthetic: ok resolve rate change +0.00 over 6 shared instances, 95% CI [+0.00, +0.00]
- synthetic: ok false done rate 0.00 (cap 0.05)
- synthetic: ok regression rate 0.00 (cap 0.05)
- synthetic: ok did not finish rate 0.00 (cap 0.10)
- synthetic: ok cost per resolved 0.383 -> 0.38 (-1%)
- synthetic: ok time per resolved 11.4 -> 12.1 (+7%)
- synthetic: ok turns per resolved 36.8 -> 37.8 (+3%)

Verdict: FAIL
