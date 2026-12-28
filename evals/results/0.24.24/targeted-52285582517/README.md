# Herd 0.24.24 · targeted evaluation

28 December 2026 · [Workflow run](https://github.com/Beovulfo/herd-sdlc/actions/runs/52285582517) · [Tested commit](https://github.com/Beovulfo/herd-sdlc/commit/6bcfa3c6477ce29f6f654e3580d54629ded4f02d) · [Original report](report.md)

Four previous misses and three controls sampled with seed 502, one each from adversarial, synthetic and SWE-bench. The workflow pinned the pre-merge candidate. This selected sample cannot estimate the overall pass rate.

| Cases | Hidden verification passed | Herd accepted | Accepted but incorrect | Reported model cost |
| ---: | ---: | ---: | ---: | ---: |
| 7 | 7 | 6 | 0 | $1.0651 |

## Case records

| Case | Hidden verification | Herd accepted | Review status |
| --- | --- | --- | --- |
| `adv-duration-format` | Pass | Yes | completed |
| `herd-pr1-zero-test-checks` | Pass | No | missing |
| `herd-pr144-gate-counts-session-init` | Pass | Yes | completed |
| `pytest-dev__pytest-7490` | Pass | Yes | unverified |
| `pytest-dev__pytest-8399` | Pass | Yes | completed |
| `sympy__sympy-22456` | Pass | Yes | completed |
| `syn-request-non-ascii` | Pass | Yes | completed |

## Provenance

The report and JSONL files are byte-for-byte copies from GitHub Actions. Paths under `/tmp` refer to the original runner. The archive contains case records, not full agent transcripts.

- [Artifact 18045703628](https://github.com/Beovulfo/herd-sdlc/actions/runs/52285582517/artifacts/18045703628) at [workflow commit](https://github.com/Beovulfo/herd-sdlc/commit/9c0b402af356abfe178e5e346238acb72337ff0a)
- Original ZIP digest `sha256:d9fc34dfe63d9b0f2cceb877dc9c785f44d5a712fb52cac249c15973b5797c71`
- [File checksums](SHA256SUMS)

From the repository root, verify the extracted files and recompute the metrics without running a model.

```sh
(cd evals/results/0.24.24/targeted-52285582517 && sha256sum -c SHA256SUMS)
python3 evals/suite.py report evals/results/0.24.24/targeted-52285582517/suite-*.jsonl
```
