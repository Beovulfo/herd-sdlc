## Results

| Block | Instances | Runs | k | Resolve rate | pass@k | pass^k | Flaky | Target tests | Regressions | Tampering | Did not finish | Looped | Skipped Herd | Mixed Herd | Saw newer Herd | herd done | False done | $ per run | $ per resolved | Min per run | Min per resolved | Turns per resolved | Peak context max | Peak context median | Diff vs fix | Suite runs per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| swe-bench | 29 | 29 | 1 | 97% | 97% | 97% | 0 | 97% | 0% | n/a | 0% | 0% | 0% | n/a | n/a | 62% | 0% | 0.032 | 0.033 | 2.1 | 2.1 | 26.6 | 95k | 72k | n/a | 0.1 |
| all | 29 | 29 | 1 | 97% | 97% | 97% | 0 | 97% | 0% | n/a | 0% | 0% | 0% | n/a | n/a | 62% | 0% | 0.032 | 0.033 | 2.1 | 2.1 | 26.6 | 95k | 72k | n/a | 0.1 |

## Against the baseline

- swe-bench: ok resolve rate change +0.00 over 29 shared instances, 95% CI [-0.10, +0.10]
- swe-bench: ok false done rate 0.00 (cap 0.05)
- swe-bench: ok regression rate 0.00 (cap 0.05)
- swe-bench: ok did not finish rate 0.00 (cap 0.10)
- swe-bench: ok cost per resolved 0.0392 -> 0.0329 (-16%)
- swe-bench: ok time per resolved 2.52 -> 2.14 (-15%)
- swe-bench: ok turns per resolved 28.3 -> 26.6 (-6%)

Verdict: ok
