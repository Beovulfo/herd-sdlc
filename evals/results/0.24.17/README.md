# Herd 0.24.17, rerun of sphinx-8595 on Haiku, 2026-12-22

Commit 19a7bb5 (PR 483), `claude-haiku-5-5`, one SWE-bench case, 3 runs, 0.12 USD
([records](rerun-swe-bench.jsonl)). Not a baseline.

All 3 runs are resolved and `herd done` accepted none, as on 0.24.16 (0 of 3). The refusal that 0.24.17 fixes is gone:
no run was asked for a criterion quoting the bug report's environment lines, and each has one human criterion, the
stated behaviour. Two other refusals now show.

| Run | Resolved | Accepted | USD | Last refusal |
| --- | --- | --- | --- | --- |
| 1 | yes | no | 0.0388 | `existing test regressed: tests.test_build_epub::test_epub_assets (failed)` |
| 2 | yes | no | 0.0485 | `existing test regressed: tests.test_build_epub::test_epub_assets (failed)` |
| 3 | yes | no | 0.0342 | `other-reading has no --cases: log it again with ...` |

- Runs 1 and 2: the test reads a `.htpasswd` file. The sandbox refuses that in the run's work folder, while the start
  commit is checked out in a temp folder where the test passes. The difference is the folder, not the change. The
  rule that denies the read was not traced.
- Run 1 also: `test_cython` cannot write `~/.pyxbld` in the sandbox. It fails on the start commit too, but it is in the
  test file the run added to, so "added test file fails" counts it.
- Run 3: Herd asked for a `--cases` folder after the first verify, when its guard no longer lets the agent create one
  without the human.
