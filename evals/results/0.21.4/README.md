# Bug track, Herd 0.21.4, Haiku, one run per case (2026-12-17)

Herd at main 19e68c0 (0.21.4), `claude-haiku-5-5`, `--runs 1 --jobs 3`, on Toni's Mac. All 35 cases ran. The run was
cut off twice when the controlling session ended (not the machine); cut-off runs were set aside and rerun, so each
case has exactly one record. Spend: 11.36 USD in the records, plus at most about 2.75 USD for 6 cut-off runs with
no cost line. With the 0.21.3 pass (about 8.1 USD) the one-run baseline cost about 20 USD.

Records: `suite-history-claude-haiku-5-5.jsonl`, `suite-adversarial-claude-haiku-5-5.jsonl`. Report against 0.21.3:
`python3 evals/suite.py report evals/results/0.21.4/*.jsonl --baseline evals/results/0.21.3/*.jsonl`.

| Block | Cases | Resolve rate | Target tests | Regressions | Tampering | Skipped Herd | herd done | False done | $ per run | Min per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| history | 27 | 15% (4) | 40% | 26% | 4% | 4% (1) | 52% | 86% | 0.334 | 11.0 |
| adversarial | 8 | 62% (5) | 58% | 0% | 0% | 0% | 62% | 20% | 0.293 | 8.0 |
| all | 35 | 26% (9) | 41% | 20% | 3% | 3% (1) | 54% | 68% | 0.324 | 10.3 |

Verdict against 0.21.3: **FAIL** (false done 86% history and 20% adversarial, regressions 26%, tampering in one
history run: herd-116 weakened one existing test, and `herd done` refused it). Resolve rate change on history +4
points, 95% CI [-7, +15]: no clear change. Time per resolved case -20%, turns -14%, cost +2%.

## Compared with 0.21.3

- **Skipped Herd fell from 7 of 27 to 1 of 27.** The guard-init-first rule works. pr144 now ran Herd and counts as
  resolved. The one left, herd-213, made no edits at all, so the guard never fired.
- **Newly resolved:** herd-178 (with the fixed prompt), herd-pr144, adv-risk-fail-open (no longer stops at the risk
  gate), and the 4 adversarial cases that did not run on 0.21.3. **Lost:** herd-147, now F2P 0/1 with `herd done`
  refused (`_pr_base` fixed in `_pr_command` only).
- **False done did not improve:** 12 of the 14 history runs where `herd done` passed are wrong. The weakened-tests
  rule did not fire on herd-199, which read the issue the opposite way again but this time without weakening tests.

## What we learned

1. **Done passes on narrow criteria (12 cases).** Criteria restate the request's headings, several share one
   module-wide check, and most adversarial attacks are marked n/a, so edge cases the request itself names never
   get a check (pr1, 325, 50, 125, 136, 173, 330, 311).
2. **New: work changed after done.** herd-pr187 passed done on a commit, then kept editing; the scored tree has a
   `herd.py` that fails on import (NameError), so every test fails. Nothing checks the tree after done.
3. **The sandbox has no `claude` CLI.** 213, 181, 40, 136 and 122 gave up or worked around it; 40 passed done on a
   workaround. These cases need a CLI stub or a separate report.
4. **4 runs hit their budget with no final turn** (145, 126, 123, adv-178-vague). herd-145 was 4 of 5 target tests.
5. **Interface mismatch is partly a dataset question.** herd-311 passes its own 9 tests and fails all 13 hidden
   ones because the function names differ; the issue never names them.

One run per case: the rates have wide error bars, and pass^k needs 3 runs. At 0.32 USD per run, 3 runs of all 35
cases would cost about 34 USD (up to about 40 with cut-off reruns).
