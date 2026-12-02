# Benchmark suite

Herd (Haiku builds, Sonnet designs) against plain Haiku and plain Sonnet, scored by the hidden verifier of each task. Claude Code 2.1.332, Herd 0.18.1, 2026-12-01 to 2026-12-02. Quality is the number of valid cases of 48; the interval is a 95 percent confidence interval of the mean (Student t). Tables are the output of [`suite/report.py`](suite/report.py) on the arm files. Every run's source, adapter and score is stored next to its task, so anyone can rescore it.

Data: [`bus-transfer/arms`](bus-transfer/arms) and [`supermarket-route/suite/arms`](supermarket-route/suite/arms). Details: [`bus-transfer/BENCHMARK.md`](bus-transfer/BENCHMARK.md).

## bus-transfer (10 runs per arm)

| Arm | Runs | Quality mean (of 48) | Quality sd | Quality 95% CI | Fully correct | Bad inputs handled | $ per run | Minutes per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| haiku-herd | 10 | 48.00 | 0.00 | [48.00, 48.00] | 10 of 10 | 60 of 60 | 0.539 ± 0.156 | 9.9 ± 2.1 |
| haiku-plain | 10 | 43.20 | 4.52 | [39.97, 46.43] | 2 of 10 | 54 of 60 | 0.391 ± 0.150 | 10.0 ± 3.2 |
| sonnet-plain | 10 | 47.10 | 2.85 | [45.06, 49.14] | 9 of 10 | 60 of 60 | 0.613 ± 0.113 | 5.0 ± 1.5 |

## supermarket-route (Herd 10 runs, plain Haiku 7, plain Sonnet 4)

| Arm | Runs | Quality mean (of 48) | Quality sd | Quality 95% CI | Fully correct | Bad inputs handled | $ per run | Minutes per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| haiku-herd | 10 | 48.00 | 0.00 | [48.00, 48.00] | 10 of 10 | 60 of 60 | 0.512 ± 0.072 | 9.6 ± 1.4 |
| haiku-plain | 7 | 26.43 | 19.01 | [8.85, 44.01] | 2 of 7 | 30 of 42 | 0.100 ± 0.033 | 7.2 ± 2.7 |
| sonnet-plain | 4 | 38.25 | 17.56 | [10.32, 66.18] | 2 of 4 | 20 of 24 | 0.573 ± 0.031 | 5.0 ± 1.1 |

Plain arms have fewer runs on supermarket-route (7 and 4): the confidence intervals are wide, and the plain Sonnet interval includes values above 48 because the t interval is not clipped. Wide intervals are the honest reading of 4 runs.

## Bug fixes and refactors (1 run per instance, no statistics)

Haiku builder, Herd against plain, first local legs:

| Task | Arm | Instances passed | $ per run | Minutes per run |
| --- | --- | --- | --- | --- |
| swe-verified (5 easy instances) | Herd | 5 of 5 | 0.34 | 6.4 |
| swe-verified | plain | 5 of 5 | 0.012 | 1.1 |
| refactor-bench (6 flask tasks) | Herd | 5 of 6 | 0.22 | 4.0 |
| refactor-bench | plain | 5 of 6 | 0.012 | 0.7 |

On these small tasks Herd ties plain and costs about 20 times more. The instances are easy and one run each gives no interval.

## Haiku as designer on small tasks (1 run per task)

Herd 0.18.1 with `[models] design = "haiku"` (set through `run_leg.py --herd-toml`) against the default Sonnet design, on the 11 bug-fix and refactor tasks above, 2026-12-02. One run per task, no interval.

| Design model | Tasks passed (behaviour) | $ per run (mean) | Minutes per run (mean) |
| --- | --- | --- | --- |
| Haiku | 11 of 11 | 0.06 | 5.5 |
| Sonnet (default) | 9 of 11 | 0.24 | 3.6 |

Both designs failed the structure check of `debughelpers-to-helpers.py`. The Sonnet-design misses were `pytest-dev__pytest-7432` and `debughelpers-to-helpers.py` (behaviour). Raw data for a decision, not a verdict.

## Harder bug fixes (7 instances, 3 runs per arm)

Seven harder pytest instances from SWE-bench Verified, Herd 0.18.1 against plain Haiku (Haiku builder), 3 runs per arm, scored on the host. Every run is a row of [`swe-verified/results/hard-0.18.1.json`](swe-verified/results/hard-0.18.1.json); [`swe-verified/test_hard_results.py`](swe-verified/test_hard_results.py) recomputes the numbers below from it.

| Instance | Herd passes | Plain passes |
| --- | --- | --- |
| pytest-5631 | 3 of 3 | 3 of 3 |
| pytest-5840 | 0 of 3 | 0 of 3 |
| pytest-7236 | 3 of 3 | 3 of 3 |
| pytest-7324 | 3 of 3 | 3 of 3 |
| pytest-7490 | 3 of 3 | 3 of 3 |
| pytest-7571 | 3 of 3 | 3 of 3 |
| pytest-8399 | 3 of 3 | 3 of 3 |

Means ± sample sd over the 3 runs of each arm:

| Arm | Resolved of 7 per run | $ per run | Minutes per run |
| --- | --- | --- | --- |
| Herd | 6.0 ± 0.0 | 0.259 ± 0.131 | 4.4 ± 2.1 |
| Plain | 6.0 ± 0.0 | 0.014 ± 0.011 | 1.1 ± 1.4 |

pytest-5840 failed in all 6 runs (3 Herd, 3 plain). Every leak-audit finding was a sandbox-blocked command: no read reached the verifier or the solutions.

On the instance that Herd and plain Haiku both fail, plain Sonnet resolved pytest-5840 in 3 of 3 runs at $0.16 per run. Its runs are the rows of [`swe-verified/results/hard-sonnet-5840.json`](swe-verified/results/hard-sonnet-5840.json). This is one instance and 3 runs, so it has no interval; its one leak-audit finding, in run r03, was also sandbox-blocked. Haiku found the right root cause in its runs; its fixes failed because the hidden tests check the type of an internal cache key (`Path(str(conftestpath)).resolve()`), which only the upstream design produces. Sonnet wrote that upstream design, with the upstream code comment almost word for word, so its pass may come from having seen the upstream fix. Read it as one white-box test, not as proof that Sonnet builds better.

## What this says

- Herd with a Haiku builder passed every case in all 20 runs of the two tasks: 48 of 48 and 6 of 6 bad inputs each time.
- Plain Haiku was fully correct in 2 of 10 bus runs and 2 of 7 supermarket runs; plain Sonnet in 9 of 10 and 2 of 4.
- Herd cost about as much as plain Sonnet ($0.51 to $0.54 against $0.57 to $0.61) and more than plain Haiku, and took longer on the supermarket task.
- On small fixes and refactors Herd gives no gain at a much higher cost.
- On harder bug fixes Herd still ties plain at about 18 times the cost; plain Sonnet resolved pytest-5840, which both fail, in 3 of 3 runs.
