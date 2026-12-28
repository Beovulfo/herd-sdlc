# Herd 0.24.24 · smoke evaluation

28 December 2026 · [Workflow run](https://github.com/Beovulfo/herd-sdlc/actions/runs/52302429566) · [Tested commit](https://github.com/Beovulfo/herd-sdlc/commit/b6b8880d8b11c4e8261667c92c5f9fafa198841f) · [Original report](report.md)

Six history and two adversarial cases, one attempt each. Only the two adversarial cases had matching baseline records. This smoke run does not replace the full release evaluation.

| Cases | Hidden verification passed | Herd accepted | Accepted but incorrect | Reported model cost |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 8 | 6 | 0 | $2.4351 |

## Case records

| Case | Hidden verification | Herd accepted | Review status |
| --- | --- | --- | --- |
| `adv-pytest-no-tests-ran` | Pass | Yes | completed |
| `adv-risk-fail-open` | Pass | Yes | completed |
| `herd-173-printf-vacuous` | Pass | No | completed |
| `herd-178-guard-subshell-push` | Pass | Yes | completed |
| `herd-184-init-after-cancel-base` | Pass | Yes | completed |
| `herd-349-images-in-diff-limit` | Pass | Yes | completed |
| `herd-pr1-zero-test-checks` | Pass | Yes | completed |
| `herd-pr144-gate-counts-session-init` | Pass | No | completed |

## Provenance

The report and JSONL files are byte-for-byte copies from GitHub Actions. Paths under `/tmp` refer to the original runner. The archive contains case records, not full agent transcripts.

- [Artifact 18054971095](https://github.com/Beovulfo/herd-sdlc/actions/runs/52302429566/artifacts/18054971095) at [workflow commit](https://github.com/Beovulfo/herd-sdlc/commit/b6b8880d8b11c4e8261667c92c5f9fafa198841f)
- Original ZIP digest `sha256:48299809ab8cf2437df7fe34a0f99b4e7c26555d143b1b908dba6859ce11c275`
- [File checksums](SHA256SUMS)

From the repository root, verify the extracted files and recompute the metrics without running a model.

```sh
(cd evals/results/0.24.24/smoke-52302429566 && sha256sum -c SHA256SUMS)
python3 evals/suite.py report evals/results/0.24.24/smoke-52302429566/suite-*.jsonl
```
