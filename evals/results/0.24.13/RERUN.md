# Targeted Haiku reruns, 2026-12-21

These runs check whether the fixes made after the 0.24.12 full eval work. They are not a full eval.

- Model `claude-haiku-5-5`, one run per case, `--split all`.
- The cases were picked from the 0.24.12 failures: 16 SWE-bench fixes that `herd done` refused although the hidden
  tests passed, and 15 bug-track cases (5 false dones, 10 refused but resolved). They say nothing about cases that
  already worked, and with one run per case, small differences can be chance.

| Set | Runs | Accepted, correct | False done | Refused, resolved | Refused, not resolved | USD |
| --- | --- | --- | --- | --- | --- | --- |
| SWE-bench 0.24.13 | 16 | 10 | 0 | 6 | 0 | 0.83 |
| SWE-bench 0.24.15 | 4 | 0 | 0 | 4 | 0 | 0.18 |
| Bug track 0.24.13 | 15 | 10 | 3 | 2 | 0 | 9.51 |
| Bug track 0.24.14 | 15 | 11 | 1 | 2 | 1 | 8.84 |
| Bug track 0.24.12 (baseline, same 15 cases) | 15 | 0 | 5 | 10 | 0 | 5.31 |

`herd done` accepted none of the 16 SWE-bench cases on 0.24.12.

## The sets

- **0.24.13** (b85223a): `herd done` stops refusing correct fixes. Records: `rerun-*.jsonl` in this folder.
- **0.24.14** (c3f2116): 0.24.13 plus the rule group request-spec, which asks for a criterion for every behaviour the
  request states. Records: [../0.24.14](../0.24.14).
- **0.24.15** (6e6f5d4): 0.24.14 plus a pytest regression suite that continues on collection errors. It ran only on
  flask-5014, sphinx-8595, requests-5414 and sphinx-9367. It unblocked none of the 4, so it was dropped from the pull
  request. Records: [../0.24.15](../0.24.15).

## Read with care

- **Cap:** each bug-track run could spend up to 2 USD. On 0.24.12 the most expensive history run cost 0.60 USD, and herd-116
  ran out of budget at 0.58 USD. The higher cap may explain part of its improvement, and part of the higher cost.
- **Prompts:** the prompts of herd-199 and adv-178-terse were changed after 0.24.12, so their improvement is not
  due to the fixes alone.
- **herd-137** on 0.24.14 is counted as refused, not as a false done, because the sandbox blocks `mktemp -d` in two of
  its human checks. The rule did not make it correct: 12 of 18 hidden tests passed.
- **herd-147** is a false done on both versions. Its request has no heading that the request-spec rule reads.
