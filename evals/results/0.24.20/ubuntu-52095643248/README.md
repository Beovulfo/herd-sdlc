# Herd 0.24.20 on Ubuntu 24.04, 2026-12-27

**FAIL. Keep 0.24.19 as the comparison baseline.** The [live run](https://github.com/Beovulfo/herd-sdlc/actions/runs/52095643248)
used plugin commit 20fb74b, runner c8bc134, Claude Haiku 5.5 and the normal route selection. The ten sandbox probes passed.
All 43 cases ran three times. All 129 ended with a model response. The benchmark reported 15.09 USD, excluding setup probes.
The [offline replay](https://github.com/Beovulfo/herd-sdlc/actions/runs/52109425798) reproduced the [report](report.md).
These records omit the ephemeral runner root. The subdirectory keeps this failed run out of automatic baseline selection.

| Block | Resolved | Accepted | Accepted despite failing hidden tests | Resolved without acceptance |
| --- | ---: | ---: | ---: | ---: |
| SWE-bench | 54/87 | 42 | 3 | 15 |
| Adversarial | 24/24 | 22 | 0 | 2 |
| Synthetic | 18/18 | 17 | 0 | 1 |
| Total | 96/129 | 81 | 3 | 18 |

The gate failed on SWE-bench resolution, down from 87/87 to 54/87. The paired change across 29 cases was
−38 percentage points (95% interval −51 to −25). The runner and plugin both changed since 0.24.19.
The records alone cannot identify the cause. The 18 resolved runs without acceptance include possible early stops.

- 26 SWE-bench runs used fewer than ten turns. None was accepted. All missed their target tests and preserved all listed passing tests.
- Three accepted runs failed all listed target and preservation tests. They were pytest-5262 pass 3 (0/107 preserved)
  and pytest-5809 passes 2 and 3 (0/3 preserved). Check verifier startup and test collection before attributing these
  to code changes. Keep held-out cases out of tuning.
- The accepted failure rate was 3/81 overall and 3/42 on SWE-bench. The latter exceeds 5% but did not exceed
  the gate's 10-point comparison margin. No test tampering was reported in the two blocks that track it.

Reproduce from the repository root with `python3 evals/release_gate.py evals/results/0.24.20/ubuntu-52095643248 0.24.20`.
Exit 1 is expected for this failed gate.
