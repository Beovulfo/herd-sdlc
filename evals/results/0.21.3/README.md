# Bug track, Herd 0.21.3, Haiku, one run per case (2026-12-16)

Herd at main 547316f (0.21.3), `claude-haiku-5-5`, `--runs 1 --jobs 3`, on Toni's Mac. The history block ran in
full (27 cases, 1 h 46 min). The adversarial block stopped when the machine went offline: 2 of 8 cases have
records, 3 were cut off, 3 never started. Spend: 7.51 USD in the records, plus about 0.55 USD estimated for the 4
runs with no result line (herd-173 and the 3 cut-off runs), so about 8.1 USD.

Records: `suite-history-claude-haiku-5-5.jsonl`, `suite-adversarial-claude-haiku-5-5.jsonl`. Report:
`python3 evals/suite.py report evals/results/0.21.3/*.jsonl`.

| Block | Cases | Resolve rate | Target tests | Regressions | Skipped Herd | herd done | False done | $ per run | Min per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| history | 27 | 11% (3) | 47% | 22% | 26% (7) | 44% | 75% | 0.245 | 10.3 |
| adversarial | 2 of 8 | 0% | 25% | 50% | 0% | 50% | 100% | 0.450 | 8.3 |

One run per case: the rates have wide error bars, and pass^k needs 3 runs. This is the "before" point for 0.21.4.

## What we learned

1. **False done is the biggest problem: 9 of the 12 `herd done` passes were wrong.** The criteria tested the
   agent's own reading of the issue with 2 to 5 checks and missed what the hidden tests check:
   - herd-199 read the issue the opposite way and rewrote 3 existing guard test files to match its change.
     0.21.4 now refuses a done when existing tests were weakened.
   - herd-184 and adv-184-noisy broke the base kept for a pushed, cancelled `herd/` branch. The test that
     guards it exists only in the fix commit, and the human criterion C5 was checked too narrowly.
   - herd-145, 311, 325, 50 and pr1 built part of the feature (2 to 15 of the target tests).
   - herd-178 and adv-178-vague missed process substitution, which the issue never named: a dataset flaw,
     fixed in the herd-178 prompt (adv-178-vague stays one line by design).
   - herd-118 failed on a message wording the issue never gave: a dataset flaw, fixed in its prompt.
2. **7 of 27 runs never ran `herd init`** (116, pr187, pr144, 124, 181, 40, 213). pr144 passed every hidden test
   but counts as a failure. 0.21.4's guard now denies edits after `/herd:run` until `herd init` succeeds.
3. **The sandbox makes 5 cases close to unsolvable.** 213, 181, 40, 136 and 122 need the `claude` CLI to
   reproduce or check the bug, and the sandbox has no API key. Runs gave up or changed only wording. These
   should be marked and either given a working CLI stub or reported apart from the rest.
4. **Time:** 10 minutes and 0.25 USD per run on average; one run (herd-173) hit the 30-minute timeout while it
   kept re-running the full suite to compare timings. No run looped.
5. **Dataset checks still miss cases.** The first wording scan read single asserted strings; herd-178's hidden
   cases are a list, so it was missed. Scan list-driven tests too before the next baseline.

Scoring was checked by hand on 178, 184, 199 and 118: the scorer resolves the real fix (`--gold`), the hidden tests
run, and the run's changes are inside the scored tree.
