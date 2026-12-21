# Herd 0.24.12, full eval on Haiku, 2026-12-21

Main 2124f1b, `claude-haiku-5-5`, one run per case, 66 runs, 15.33 USD in total.

## Bug track (valid): gate ok against 0.23.1

| Block | Resolved | False done | Did not finish | Tampering | USD | Agent minutes |
| --- | --- | --- | --- | --- | --- | --- |
| history | 14 of 23 | 4 of 14 accepted | 0 | 0 | 9.93 | 240 |
| adversarial | 6 of 8 | 1 of 5 accepted | 0 | 0 | 2.17 | 63 |
| synthetic | 6 of 6 | 0 of 2 accepted | 0 | 0 | 1.44 | 45 |

Full numbers and the comparison: [report.md](report.md). Synthetic has no baseline yet. One run per case, so the
intervals are wide.

## SWE-bench (not a valid Herd measurement): Herd's hooks were not running

29 of 29 resolved (dev 20 of 20, held out 9 of 9), 1.80 USD, 123 agent minutes. The hidden tests did pass, but do not
use this as a baseline for Herd:

- The block was started with `--python /opt/homebrew/bin`. The option wants an install folder that holds `bin/python3`,
  so each run's `python3` shim pointed Herd's scripts at a file that does not exist, and Herd's hooks (init guard, edit
  guard, design record) failed.
- No run has a `design.json`, which `herd done` requires on this route. `herd done` accepted 1 of 29, so the 0% false
  done in [swe-bench-report.md](swe-bench-report.md) rests on one run.
- `suite.py` did not catch it: `run_leg.py` refuses a `--python` with no `bin/python3` only when started directly.
- The SWE-bench verifier does not count tampering (n/a in the report).
