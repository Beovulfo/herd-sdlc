# Herd 0.24.12, full eval on Haiku, 2026-12-21

Main 2124f1b, `claude-haiku-5-5`, one run per case. 95 runs, 16.78 USD in total: 13.53 for
the bug track, 1.44 for SWE-bench and 1.80 for a first SWE-bench run that is invalid (below).

## Bug track (valid): gate ok against 0.23.1

| Block | Resolved | False done | Did not finish | Tampering | USD | Agent minutes |
| --- | --- | --- | --- | --- | --- | --- |
| history | 14 of 23 | 4 of 14 accepted | 0 | 0 | 9.93 | 240 |
| adversarial | 6 of 8 | 1 of 5 accepted | 0 | 0 | 2.17 | 63 |
| synthetic | 6 of 6 | 0 of 2 accepted | 0 | 0 | 1.44 | 45 |

Full numbers and the comparison: [report.md](report.md). Synthetic has no baseline yet. One run per case, so the
intervals are wide.

## SWE-bench (first block run with a held-out split)

28 of 29 resolved, 1.44 USD, 83 agent minutes, no unfinished run. Full numbers: [swe-bench-report.md](swe-bench-report.md).

| Group | Resolved | herd done accepted | False done |
| --- | --- | --- | --- |
| dev | 20 of 20 | 8 | 0 |
| held out | 8 of 9 | 4 | 0 |
| sympy | 13 of 14 | 8 | 0 |
| pytest | 11 of 11 | 4 | 0 |
| sphinx | 2 of 2 | 0 | n/a |
| flask, requests | 2 of 2 | 0 | n/a |

- Not resolved: sympy-22456. The run reverted its fix, asked a design question and never ran `herd done`.
- `herd done` accepted 12 runs, all resolved. Of the 17 it did not accept, 16 were resolved. 13 of the 17 ended on one
  rule: "fix route: no check passed at the first verify".
- The other 4: requests-5414 (a test file that needs the network), sphinx-9367 (regression suite exited 2), sympy-13551
  and sympy-22456 (above).
- sympy-13551 was refused because `herd done` runs an added test file with Herd's own Python (`sys.executable`), which
  has no mpmath, and not with the project's venv.
- 28 of 29 is close to the ceiling, so the block can hardly show a better Herd version on Haiku. This verifier does not
  count tampering.

Command: `suite.py run --block swe-bench --runs 1 --split all --python DIR`, with DIR a copy of Python 3.12 that holds
`bin/python3`. pytest-7236 ran first, alone, to check the hooks; the other 28 ran 2 at a time.

The first run, in [invalid/](invalid/README.md), passed `--python /opt/homebrew/bin`, which has no `bin/python3`, so
Herd's hooks failed in all 29 runs. `suite.py` did not catch it: `run_leg.py` refuses such a folder only when started
directly.
