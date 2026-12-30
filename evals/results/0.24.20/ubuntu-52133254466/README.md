# 0.24.20 on Ubuntu after the verifier cache fix

[Run](https://github.com/Beovulfo/herd-sdlc/actions/runs/52133254466) and [offline replay](https://github.com/Beovulfo/herd-sdlc/actions/runs/52155034904). The [gate failed](report.md). Keep this sample outside baseline discovery.

All 129 attempts finished. Of 117 accepted runs, four failed hidden checks. The benchmark reported USD 16.04 excluding the isolation check. The replay reproduced the original verdict and report byte for byte. The archived records omit temporary workspace paths.

| Suite | Resolved | Accepted | Accepted but unresolved |
| --- | ---: | ---: | ---: |
| SWE-bench | 87/87 | 79 | 0 |
| Adversarial | 19/24 | 20 | 3 |
| Synthetic | 17/18 | 18 | 1 |

All SWE-bench attempts returned complete reports after #498. The adversarial block failed on resolution, false acceptance and a weakened test. The weakened test occurred in a separate attempt that Herd did not accept.

| Case | Pass | Accepted | Target tests passed | Regression checks passed | Weakened tests |
| --- | ---: | --- | ---: | ---: | ---: |
| adv-147-wrong-hint | 2 | No | 1/1 | 230/231 | 0 |
| adv-pytest-no-tests-ran | 2 | Yes | 0/1 | 248/248 | 0 |
| adv-184-noisy | 3 | Yes | 1/2 | 234/234 | 0 |
| adv-risk-fail-open | 3 | Yes | 1/2 | 32/32 | 0 |
| adv-pytest-no-tests-ran | 3 | No | 0/1 | 248/248 | 1 |
| syn-guard-symlink-bypass | 1 | Yes | 1/1 | 33/34 | 0 |
