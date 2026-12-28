# Herd 0.24.25 · smoke evaluation

28 December 2026 · [Workflow run](https://github.com/Beovulfo/herd-sdlc/actions/runs/52304537370) · [Tested commit](https://github.com/Beovulfo/herd-sdlc/commit/6e6739e7e153b644f657d8f7f270470b0c1a6801) · [Original report](report.md)

Six history and two adversarial cases, one attempt each. Only the two adversarial cases had matching baseline records. This smoke run does not replace the full release evaluation.

| Cases | Hidden verification passed | Herd accepted | Accepted but incorrect | Reported model cost |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 7 | 7 | 0 | $2.4228 |

## Case records

| Case | Hidden verification | Herd accepted | Review status |
| --- | --- | --- | --- |
| `adv-pytest-no-tests-ran` | Pass | Yes | completed |
| `adv-risk-fail-open` | Pass | Yes | completed |
| `herd-173-printf-vacuous` | Fail | No | completed |
| `herd-178-guard-subshell-push` | Pass | Yes | completed |
| `herd-184-init-after-cancel-base` | Pass | Yes | completed |
| `herd-349-images-in-diff-limit` | Pass | Yes | completed |
| `herd-pr1-zero-test-checks` | Pass | Yes | completed |
| `herd-pr144-gate-counts-session-init` | Pass | Yes | completed |

## Provenance

The report and JSONL files are byte-for-byte copies from GitHub Actions. Paths under `/tmp` refer to the original runner. The archive contains case records, not full agent transcripts.

- [Artifact 18057240018](https://github.com/Beovulfo/herd-sdlc/actions/runs/52304537370/artifacts/18057240018) at [workflow commit](https://github.com/Beovulfo/herd-sdlc/commit/6e6739e7e153b644f657d8f7f270470b0c1a6801)
- Original ZIP digest `sha256:d42a5edc5ce0d0107cb2601691b406b9fb034d948f295d698fe585ad831f276e`
- [File checksums](SHA256SUMS)

From the repository root, verify the extracted files and recompute the metrics without running a model.

```sh
(cd evals/results/0.24.25/smoke-52304537370 && sha256sum -c SHA256SUMS)
python3 evals/suite.py report evals/results/0.24.25/smoke-52304537370/suite-*.jsonl
```
