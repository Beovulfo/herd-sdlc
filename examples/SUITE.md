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

## M6: Herd 0.19.0

Herd at commit 115c828 on `herd/m6` (the runs say 0.18.2+), released as 0.19.0. Model claude-haiku-5-5, default settings: 66 runs launched, 66 counted, 2026-12-03. The 0.18.1 rows are the recorded results and were not re-run. Data: [`suite/results/m6`](suite/results/m6). Script: [`suite/report_m6.py`](suite/report_m6.py).

| Task set | Herd | Claude Code | Runs | Correct | Quality mean of 48 (min) | Bad inputs handled | $ per run | Minutes per run | Runs live at start (mean, min to max) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| supermarket-route | 0.18.1 | 2.1.333 | 10 | 10 of 10 | 48.00 (48) | 60 of 60 | 0.512 ± 0.072 | 9.6 ± 1.4 | - |
| supermarket-route | 0.19.0 (M6) | 2.1.335 | 6 | 5 of 6 | 46.83 (41) | 35 of 36 | 0.601 ± 0.163 | 13.2 ± 4.9 | 3.5 (1 to 6) |
| bus-transfer | 0.18.1 | 2.1.332 (3), 2.1.333 (7) | 10 | 10 of 10 | 48.00 (48) | 60 of 60 | 0.539 ± 0.156 | 9.9 ± 2.1 | - |
| bus-transfer | 0.19.0 (M6) | 2.1.335 | 6 | 6 of 6 | 48.00 (48) | 36 of 36 | 0.673 ± 0.173 | 14.1 ± 6.0 | 4.7 (4 to 6) |
| 11 small tasks | 0.18.1 | 2.1.333 | 11 | 9 of 11 | - | - | 0.241 ± 0.039 | 3.6 ± 1.5 | - |
| 11 small tasks | 0.19.0 (M6) | 2.1.335 | 33 | 29 of 33 | - | - | 0.055 ± 0.035 | 4.7 ± 1.4 | 3.2 (1 to 6) |
| 11 small tasks | 0.18.1 (Haiku design) | 2.1.333 | 11 | 10 of 11 | - | - | 0.061 ± 0.013 | 5.5 ± 1.5 | - |
| 7 hard tasks | 0.18.1 | 2.1.333 | 21 | 18 of 21 | - | - | 0.259 ± 0.131 | 4.4 ± 2.1 | - |
| 7 hard tasks | 0.19.0 (M6) | 2.1.335 | 21 | 17 of 21 | - | - | 0.061 ± 0.014 | 5.6 ± 1.5 | 3.4 (1 to 5) |

### Routes taken

The route at `herd init` (start) and the route in task.toml at the end of the run (end).

| Task set | Runs | Standard from start | Fix throughout | Fix converted to standard |
| --- | --- | --- | --- | --- |
| supermarket-route | 6 | 6 | 0 | - |
| bus-transfer | 6 | 6 | 0 | - |
| 11 small tasks | 33 | 0 | 33 | - |
| 7 hard tasks | 21 | 0 | 20 | m6g-swh4-r01 |

### Right-to-wrong runs

M6 runs that failed where 0.18.1 passed. The supermarket-route 0.18.1 runs were all correct; for the small set the 0.18.1 default run of the same task passed; for the hard set all three 0.18.1 runs of the same instance passed.

- m6g-sm-r02 (quality 41 of 48, route standard)
- m6g-ref4-r03 (route fix)
- m6g-swh4-r03 (route fix)

Converted from the fix route to the standard route: m6g-swh4-r01 (passed).

### Quality bar

One-sided Fisher exact test on the correct runs, and on the bad inputs handled of the total, against 0.18.1: p is the chance of this few correct runs or fewer if both were equally good. PASS when every p is 0.05 or more.

| Task set | p (correct lower) | p (bad inputs lower) | Result |
| --- | --- | --- | --- |
| supermarket-route | 0.3750 | 0.3750 | PASS |
| bus-transfer | 1.0000 | 1.0000 | PASS |
| 11 small tasks | 0.8456 | - | PASS |
| 7 hard tasks | 0.5000 | - | PASS |

### Cost bar

Cost bar: $ per run at least 20 percent lower than 0.18.1, in three weightings. Run-weighted is the bar as planned in issue 244.

| Weighting | Change | Bar | Result |
| --- | --- | --- | --- |
| run-weighted | -54.5 percent | at least 20 percent lower | PASS |
| same task mix as 0.18.1 | -21.3 percent | at least 20 percent lower | PASS |
| equal weight per task set | -10.4 percent | at least 20 percent lower | FAIL |

The release request quoted -21.4 percent for the same task mix. Dividing by the 0.18.1 mean rounded to $0.3576 gives -21.4 percent. The table rounds only the result.

On the standard route cost rose by 17 percent on supermarket-route and 25 percent on bus-transfer against the recorded 0.18.1 rows. The control below runs both Herd versions on Claude Code 2.1.335, and the rise comes with the Claude Code version, not with Herd 0.19.0: the 0.18.1 re-run cost $0.567 and $0.834 per run against $0.601 and $0.673 for 0.19.0 (Welch t -0.36 and 0.98, not significant).

### Control: same Claude Code

Herd v0.18.1 re-run on Claude Code 2.1.335, next to 0.19.0 (M6) on the same version. Model claude-haiku-5-5, six runs per cell, same tasks and checks as M6. Data: [`suite/results/m6/control`](suite/results/m6/control).

| Task set | Herd | Claude Code | Runs | Correct | Quality mean of 48 (min) | Bad inputs handled | $ per run | Minutes per run (as recorded) | Minutes per run (all turns) | Long designers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| supermarket-route | 0.18.1 (re-run) | 2.1.335 | 6 | 5 of 6 | 47.83 (47) | 36 of 36 | 0.567 ± 0.163 | 9.3 ± 4.4 | 10.3 ± 2.4 | 1 of 6 |
| supermarket-route | 0.19.0 (M6) | 2.1.335 | 6 | 5 of 6 | 46.83 (41) | 35 of 36 | 0.601 ± 0.163 | 13.2 ± 4.9 | 13.2 ± 4.9 | 2 of 6 |
| bus-transfer | 0.18.1 (re-run) | 2.1.335 | 6 | 6 of 6 | 48.00 (48) | 36 of 36 | 0.834 ± 0.365 | 10.7 ± 6.8 | 14.1 ± 5.4 | 3 of 6 |
| bus-transfer | 0.19.0 (M6) | 2.1.335 | 6 | 6 of 6 | 48.00 (48) | 36 of 36 | 0.673 ± 0.172 | 14.1 ± 6.0 | 14.1 ± 6.0 | 4 of 6 |

| Task set | Welch t (df), $ per run | Welch t (df), minutes (all turns) |
| --- | --- | --- |
| supermarket-route | -0.36 (10.0) | -1.31 (7.4) |
| bus-transfer | 0.98 (7.1) | 0.02 (9.9) |

Long designer: more than 30,000 Sonnet output tokens in the run. Minutes as recorded are the last turn's duration. Runs with more than one turn: m6c-bus-r05 had 2 turns of 20.4, 0.1 min; m6c-sm-r04 had 2 turns of 5.5, 0.9 min. All turns is the sum of the turn durations, not wall clock. The score file of m6c-bus-r05 shows usd 0 and min 0 because its transcript did not end in a result line; its cost is the result line's, as in control.json.

Limits: six runs per cell, so a smaller difference between the versions cannot be ruled out. The re-run against the recorded 0.18.1 rows is within noise too (Welch t 0.78 on supermarket-route and 1.88 on bus-transfer, $ per run, re-run minus recorded). Versions are copied from run transcripts that are not committed. The supermarket-route arm file says 2.1.332, but its ten transcripts report 2.1.333.

Small and hard sets, same version (issue #244 comment, 2026-12-04): 0.18.1 re-run 30 of 33 and 18 of 21 correct, $0.257 and $0.294 per run; 0.19.0 29 of 33 and 17 of 21, $0.055 and $0.061 per run, 79 percent lower on both (no significant difference in correct runs, Fisher p 0.5).

## What this says

- Herd with a Haiku builder passed every case in all 20 runs of the two tasks: 48 of 48 and 6 of 6 bad inputs each time.
- Plain Haiku was fully correct in 2 of 10 bus runs and 2 of 7 supermarket runs; plain Sonnet in 9 of 10 and 2 of 4.
- Herd cost about as much as plain Sonnet ($0.51 to $0.54 against $0.57 to $0.61) and more than plain Haiku, and took longer on the supermarket task.
- On small fixes and refactors Herd gives no gain at a much higher cost.
- On harder bug fixes Herd still ties plain at about 18 times the cost; plain Sonnet resolved pytest-5840, which both fail, in 3 of 3 runs.
