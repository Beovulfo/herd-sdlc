# Herd 0.24.18, the judge of changed tests, 2026-12-22

0.24.18 lets the reason a test fails decide whether the task may change it (PR 484). It answers the three refusals in
[STANDARD.md](../0.24.15/STANDARD.md). Total spend 1.56 USD. Not a baseline.

## The judge on kept runs

Sonnet, with the text of `herd-judge.md` as its instructions, on copies of the three refused 0.24.15 runs. This does
not go through the SubagentStop hook. 0.28 USD.

| Copy of | Changed tests | Verdict |
| --- | --- | --- |
| pytest-7324, sympy-22914, adv-178-terse | 5 wrong tests the builder corrected | `test-wrong` for all 5 |
| sympy-22914 with a deliberately broken fix | 3 tests bent to pass on it, 2 of them also with the real correction | `code-wrong` for all 3 |

Two faults showed, both changed in 42aa84d:

- `judge-brief` ran the `pytest` command, which a checkout of pytest itself does not have, so the pytest-7324 tests
  could not be judged (the verdicts above used a small launcher). It now falls back to `python -m pytest`; on a fresh
  copy without the launcher it names both reasons.
- The judge shortened the `herd` command and lost its Python. Its instructions now say to copy it as given.

## The three cases again

Commit 7fed267, session and build on `claude-haiku-5-5`, design on `claude-sonnet-5-5`, one run per case
([SWE-bench](rerun-swe-bench-standard.jsonl), [adversarial](rerun-adversarial-standard.jsonl)). 1.23 USD.

| Case | Resolved | Accepted | Route | USD |
| --- | --- | --- | --- | --- |
| pytest-7324 | yes | yes | standard | 0.2421 |
| sympy-22914 | yes | yes | standard | 0.1795 |
| adv-178-terse | yes | yes | standard | 0.8077 |

No run lost a check of a test after its red run, so none asked for the judge. These runs do not show that the rule
works.

## One live run through the hook

Commit 42aa84d, a toy project with a wrong key in the test, corrected after red. 0.045 USD. `herd done` refused and
named the judge; Haiku spawned it on Sonnet; the hook recorded `test-wrong` in `judged-tests.json`; `herd done` then
passed, and the decision is in the report.

## Not tried

A `code-wrong` verdict through the hook with a real model (unit tests cover it), and a real bug fix that needs the
judge in a live run.
