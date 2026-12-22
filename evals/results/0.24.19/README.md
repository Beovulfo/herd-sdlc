# Herd 0.24.19, reruns of sphinx-8595 on Haiku, 2026-12-22

PR 486, `claude-haiku-5-5`, one SWE-bench case. Not a baseline: that is
[BASELINE.md](BASELINE.md), run afterwards, where 2 of 3 runs of this case were accepted.

**sphinx-8595 is still a known refusal: no live run of it has been accepted.** All 6 runs are resolved and none was
accepted, so none was a false done. The false regression that refused it is fixed in a check without a model; no live
run has reached that check since.

| Records | Commit | Runs | Resolved | Accepted | USD | What stopped them |
| --- | --- | --- | --- | --- | --- | --- |
| [rerun](rerun-swe-bench.jsonl) | abc851c | 3 | 3 | 0 | 0.11 | `existing test regressed: tests.test_build_epub::test_epub_assets (failed)` |
| [rerun2](rerun2-swe-bench.jsonl) | 9e32465 | 3 | 3 | 0 | 0.08 | they stopped before `herd done`, each saying its budget was too small |

- rerun: the first build's recheck gave no answer. A `cert.pem` the sandbox hides makes pytest fail to list any test, so
  the last step found no test file. 9e32465 finds the file from the test's id.
- rerun2: the runs had 0.07 to 0.13 USD each, less than the earlier ones, and none reached that limit. 2 of the 3 were
  also refused at the first `herd verify` for an other-reading note with no `--example`.

## The repair, checked without a model

On a copy of run 1 of the first rerun, with the same files denied and ports blocked, on 9e32465:

- The finished code: no refusal, and the report names `test_epub_assets` as failing only in that folder (131 s).
- The same code with the epub builder broken on purpose (`config.epub_css_files = []`): `test_epub_assets` and
  `test_epub_css_files` are both refused (127 s).
