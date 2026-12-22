# Herd 0.24.15, scoring blocks on Haiku, 2026-12-22

Commit 66259dc (PR 480), `claude-haiku-5-5`, one run per case, `--split all`, on the three blocks Herd is judged on:
SWE-bench, adversarial and synthetic. 43 runs, 5.98 USD in total (cap 8). The history block stays on hold.

## Headline

`herd done` accepted 31 runs and none of them was a false done: **0%, under the 5% target** (0.24.14: 1 of 26,
3.8%). Accepted correct work rose from 26 to 31 runs. One run per case, so the interval is wide.

| Block | Resolved | herd done accepted | False done | Refused, resolved | Refused, not resolved | USD | Agent minutes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| SWE-bench | 28 of 29 | 18 | 0 | 10 | 1 | 0.92 | 60 |
| adversarial | 8 of 8 | 7 | 0 | 1 | 0 | 2.76 | 84 |
| synthetic | 6 of 6 | 6 | 0 | 0 | 0 | 2.30 | 68 |

Every gate against 0.24.14 is ok: [report.md](report.md) (adversarial, synthetic) and
[swe-bench-report.md](swe-bench-report.md). Cost per resolved run fell 16% on SWE-bench and rose 13 to 14% on
adversarial and synthetic.

## The new first-verify refusals

- "a check could not run" fired in 2 runs (pytest-7432, pytest-5809: `command 'pytest' not found`). Both fixed
  the check and were accepted.
- "would refuse this other-reading note" fired in 4 runs. pytest-7324 got through and was accepted. pytest-7982
  never passed a first verify, and sympy-23262 and sympy-24213 were still refused on the other-reading note.

## Refused although resolved (11 runs)

The last refusal of each run, cut to 200 characters.

- flask-5014, sphinx-9367: `not done: regression check unavailable: suite report unavailable: suite exited 2 (not a completed test run)`
- requests-5414, pytest-7982: `not done: no evidence yet: run `herd verify``
- pytest-7236, sympy-19954: `not done: fix route: no check failed at the first verify, so the fix is not shown to change anything`
- sphinx-8595: `not done: human criteria C3, C4, C5, C6, C7, C8 share one check: give each its own check that tests that criterion alone`
- sympy-19637: `not done: the check of human criterion C1 changed after the first verify: restore it ...`
- sympy-23262: `not done: adversarial pass incomplete (skills/run/adversarial.md): other-reading (its command fails) ...`
- sympy-24213: `not done: other-reading has no --cases: log it again with ...`
- adv-178-terse: `not done: open #1 says C6 is not fully met, and C6 is a human criterion: meet it and close the note ...`

Not resolved: sympy-22456 (`no evidence yet: run `herd verify``).

## Routes

43 runs: 37 on the fix route, 4 quick, 1 standard (adv-178-terse) and 1 that never reached `herd init` (sympy-22456).
These cases mostly test the fix route; the standard route is barely covered here. 12 cases were then run on it: [STANDARD.md](STANDARD.md).
