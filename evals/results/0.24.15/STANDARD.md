# Complex bug fixes on the standard route, 2026-12-22

`herd init` sends a bug in a repository with code to the fix route, so the scoring blocks barely test the standard
route (1 of 43 runs in this folder's [README.md](README.md)). These 12 runs ask for it with `suite.py run --standard`.

- Herd 66259dc (0.24.15), session and build on `claude-haiku-5-5`, design on `claude-sonnet-5-5`, one run per case.
- Cases: the 9 "15 min - 1 hour" SWE-bench cases that are not held out, sympy-19954 (not resolved on 0.24.14),
  adv-184-noisy (false done on 0.24.14) and adv-178-terse (refused on 0.24.14).
- All 12 records show route `standard` and design `claude-sonnet-5-5`.
- The comparison is with the same 12 cases of the 0.24.15 run. One run per case: a difference of one case is noise.

| | `--standard` | 0.24.15 run |
| --- | --- | --- |
| Resolved | 12 of 12 | 12 of 12 |
| herd done accepted | 9 | 8 |
| False done | 0 | 0 |
| Refused, resolved | 3 | 4 |
| USD | 3.46 | 1.17 |
| Agent minutes | 58 | 46 |

Only the 10 SWE-bench cases compare a Sonnet design with a Haiku one: 8 against 7 accepted, 2.44 against 0.37 USD.
The two adversarial cases have a Sonnet design in both columns (this repository's `herd.toml` names it), and
adv-178-terse was on the standard route in both. pytest-8399 took the quick route in the 0.24.15 run.

## Refused on one route, accepted on the other

- **pytest-7236, sympy-19954, sympy-24213** (refused on the fix route, "no check failed at the first verify"):
  accepted here. That rule exists only on the fix route, but these runs would have met it: each had a check that
  failed at the first verify because of the reported bug.
- **pytest-7324, sympy-22914** (accepted on the fix route): refused here, see below.

## The three refusals

pytest-7324, sympy-22914 and adv-178-terse all got `existing test file ... was weakened since the red run`. In each,
the designer wrote a new test file before the red run and one of its tests was wrong: a lookup of a key that never
exists, an argument this pytest version does not have, an argument order nobody asked for, a command the request
says must stay allowed. The builder corrected it, and the rule (issue #420) counts that as weakening. No flagged
change loosened a right test. For pytest-7324 it was the only reason. The others also had `one-bad-part has no --refuses`.

adv-178-terse had one more cause: `herd verify --red` told the designer to tighten C2, a criterion that something
must stay as it is, because it passed already. The designer changed the check, and `herd done` refused the change.
