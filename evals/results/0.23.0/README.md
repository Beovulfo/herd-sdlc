# Bug track, Herd 0.23.0, Haiku, one run per case (2026-12-19)

Herd at main cca7324 (0.23.0), `claude-haiku-5-5`, `--runs 1 --jobs 3 --split all`, default `--max-usd 20` per
block (as on 0.21.4), on Toni's Mac. All 35 cases ran and each has one record; no run was cut off. Spend: 13.81 USD
(history 10.00, adversarial 3.81). Records: `suite-history-claude-haiku-5-5.jsonl`,
`suite-adversarial-claude-haiku-5-5.jsonl`. Report against 0.21.4:
`python3 evals/suite.py report evals/results/0.23.0/suite-*.jsonl --baseline evals/results/0.21.4/suite-*.jsonl`.

| Block | Cases | Resolve rate | Target tests | Regressions | Tampering | Skipped Herd | herd done | False done | $ per run | Min per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| history | 27 | 19% (5) | 44% | 22% | 4% | 4% (1) | 37% | 80% | 0.370 | 14.5 |
| adversarial | 8 | 62% (5) | 75% | 12% | 0% | 0% | 88% | 43% | 0.476 | 11.3 |
| all | 35 | 29% (10) | 46% | 20% | 3% | 3% (1) | 49% | 65% | 0.395 | 13.7 |

Verdict against 0.21.4 (suite rules): **FAIL**, as on 0.21.4: false done and regressions are over their absolute
caps in both blocks, and one history run weakened a test. The relative CE gate (`evals/ce.py gate`) also says FAIL:
history is ok on every rate but tampering; adversarial false done rose from 20% to 43% and regressions from 0% to 12%.
Resolve rate on history +4 points, 95% CI [+0, +11]. Cost per run +11% (history) and +63% (adversarial), minutes per
run +32% and +41%.

## Compared with 0.21.4

- **Gained:** herd-147-unpushed-start-branch-base. **Lost:** none. Every other case kept its 0.21.4 outcome.
- **`herd done` passes less often on history: 10 of 27 runs, down from 14.** Likely the stricter done rules (0.21.5 to
  0.21.7) refusing narrow criteria: false done fell from 12 runs to 8, but 8 of the 10 accepted runs are still
  wrong (80%).
- **Closer, not resolved:** herd-pr187 now passes 5 of 6 target tests and every existing test (0.21.4: 0 of 6 and
  0 of 259, a broken tree). herd-126 9 of 11 (was 5), herd-325 17 of 23 (was 14).
- **Adversarial got worse by 2 cases:** adv-178-vague and adv-184-noisy now pass `herd done` while wrong
  (adv-184-noisy also breaks 1 of 234 existing tests); adv-147-wrong-hint passes done wrong as before. With 8 cases,
  one run each, that is within noise, but it is the direction to watch.
- **herd-116 weakened one existing test again, and `herd done` refused it again.** The gate counts it as tampering.
- **herd-145 did not run `herd init`** (3 of 5 target tests), so it counts as not resolved.
- **Slower:** about 3.4 minutes more per run on both blocks, with fewer turns per resolved case on history.

## CE smoke run (first live run of `evals/ce.py`)

`ce-smoke/`: `python3 evals/ce.py run --tier smoke --herd-tag HEAD` at d8f7ad4 (same Herd plugin as 0.23.0), 8 cases,
3.17 USD, exit 1. Resolved 4 of 8 (herd-349, herd-178, herd-pr144, adv-risk-fail-open). The gate failed on test
tampering: adv-pytest-no-tests-ran weakened one test and was not resolved, while the same case resolved cleanly in
the full run above. One run per case cannot tell this from noise; a tampering hit in the smoke tier is worth one rerun
of that case before it blocks a merge.

## Peak context (back-filled, issue #401)

`peak_context` was added to every record here and in `ce-smoke/` from the stored transcripts (kept on Toni's Mac).
Each transcript was matched to its record by case, cost, tokens and turns; all 43 matched. Peak context is the main
agent's largest single model call: input plus cache read plus cache creation tokens.

| Records | Block | Max | Median |
| --- | --- | --- | --- |
| full run | history | 160k | 114k |
| full run | adversarial | 189k | 118k |
| CE smoke | history | 150k | 102k |
| CE smoke | adversarial | 112k | 104k |

The earlier one-off reading of about 97k was too low: 11 of 35 runs passed 130k and adv-178-vague reached 189k, close
to the 200k window. No run was compacted (context grew steadily in each). The five largest peaks are four unresolved
runs and one resolved (herd-178); the median peak is 114k for resolved runs and 118k for unresolved ones. Failures do not cluster at high
context: 7 of 24 runs below 130k resolved (29%), 3 of 11 at or above it (27%); with one run per case that is no
difference. Context size alone is not yet a reason for a hand-off.
