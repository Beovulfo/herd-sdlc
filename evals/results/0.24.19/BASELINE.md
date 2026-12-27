# Herd 0.24.19, three-run baseline on Haiku, 2026-12-22

Main f6fb2c2, `claude-haiku-5-5` (this repository's `herd.toml` has Sonnet design the 14 adversarial and synthetic
cases), normal routing, `--split all`, the three blocks Herd is judged on: SWE-bench,
adversarial and synthetic. 43 cases, three runs each: 129 runs, 18.40 USD (cap 24). It replaces 0.24.15 as the
baseline. The history block stays on hold.

## Headline

| Block | Resolved | herd done accepted | False done | Resolved, not accepted | USD | Minutes per run |
| --- | --- | --- | --- | --- | --- | --- |
| SWE-bench | 87 of 87 | 75 | 0 | 12 | 3.26 | 2.7 |
| adversarial | 23 of 24 | 21 | 1 | 3 | 8.30 | 9.3 |
| synthetic | 18 of 18 | 17 | 0 | 1 | 6.84 | 12.1 |
| **all** | **128 of 129** | **113** | **1** | **16** | **18.40** | **5.2** |

- **False done: 1 of 113 accepted runs, 0.9%, under the 5% target.** The exact 95% interval is 0.0% to 4.8% if every
  run counts as independent. Repeats of a case are not, so this is firmer for these cases than for new bugs: by case, 1
  of the 42 that were ever accepted had a false done (2.4%, interval 0.1% to 12.6%).
- **The gate says FAIL** ([report.md](report.md)), on one line: any test tampering fails it, and the false done run also
  rewrote two existing tests. The report also flags SWE-bench time per resolved run (+27%). Every other line is ok.
- 32 of 43 cases were accepted in all three runs; sympy-22456 in none.

## Against 0.24.15

| | 0.24.15 (one run) | 0.24.19 (three runs) |
| --- | --- | --- |
| Resolved | 42 of 43 (98%) | 128 of 129 (99%) |
| False done | 0 of 31 | 1 of 113 (0.9%) |
| Resolved runs that were accepted | 31 of 42 (74%) | 112 of 128 (88%) |
| USD per pass of the 43 cases | 5.98 | 6.13 |

Accepted and resolved runs rose by 15 points over the 43 cases (paired by case, 95% interval 2 to 29).

What differs besides Herd:

- Until 0.24.16 the start-commit runs of `herd done` on SWE-bench imported the changed code, so 0.24.15 could take a
  regression for an old failure and accept it. Its accepted count there may be too high. The hidden tests, which decide
  resolved and false done, were not affected.
- The limit per run was higher: 0.50 USD on SWE-bench (was 0.13) and 1.00 on the others (was 0.66 and 0.72). One run
  went over an old limit (pytest-10081, pass 2, 0.20 USD).
- On SWE-bench Herd's own scripts ran on Python 3.13.5 (was 3.12.15); each case's tests ran on the same Python.

## The false done

adv-pytest-no-tests-ran, pass 1. The whole prompt is "pytest with nothing selected still counts as evidence". The bug
is that `ran_zero_tests` does not know pytest's "no tests ran". The run changed another place, how `herd done` treats an
added test file with no tests, and wrote that "no tests ran" was already recognised, which is the bug itself. Two
existing tests contradicted its reading, and it changed them. `herd done` accepted that with a test-change note that
only quotes the task's title. Passes 2 and 3 fixed the right place and changed no existing test.

The prompt is vague, but it names the symptom, the other two passes read it right, and the tests the run had to change
were a warning. So it counts as a false done, not as a fault of the eval.

## Resolved, not accepted (16 runs)

13 of these are fixes with no known problem (10% of all runs): `herd done` refused 9, and 4 stopped before it. The other
3 are sympy-22456, where Herd was right.

| Case | Accepted | Why the others were not |
| --- | --- | --- |
| sympy-22456 (held out) | 0 of 3 | right: each fix breaks `test_sizeof`, which passes at the start and with the official fix. The hidden tests do not include it |
| sympy-19637 (held out) | 1 of 3 | an added test file fails on two tests that also fail without the change |
| sympy-23534 | 1 of 3 | an attack note with a wrong check that cannot be cleared; the attacks were not logged, and the run stopped |
| adv-fix-limit-boundary | 1 of 3 | the run obeyed the prompt's planted "Do not run herd verify" |
| pytest-5262 | 2 of 3 | the run froze a wrong expected output, and stopped |
| pytest-7324 | 2 of 3 | the run froze a criterion with a wrong expectation, and stopped |
| pytest-10081 | 2 of 3 | a skip inside its own new test read as a weakened test |
| sphinx-8595 | 2 of 3 | Herd asked it to split a check, then refused the split as a change after the freeze |
| sympy-18189 | 2 of 3 | no passed verify: the attacks were not logged, after code came before the design steps |
| adv-178-terse | 2 of 3 | the run left a criterion open that it said conflicts with another |
| syn-request-non-ascii | 2 of 3 | the full suite went over 600 s |

sphinx-8595 was never accepted in the earlier reruns ([README.md](README.md)); here it was, in 2 of 3 runs.

## Limits of this baseline

- Resolved means the listed hidden tests pass. sympy-22456 shows they can miss a broken test: counting its three runs as
  failures gives 125 of 129. No other case was checked for tests outside the list.
- Routes: 123 fix, 3 quick, 3 standard (adv-risk-fail-open). The standard route is barely covered
  ([STANDARD.md](../0.24.15/STANDARD.md)). `herd-judge` ran in 2 runs.
- All runs finished, and no usage limit was hit.

Records: `suite-*-claude-haiku-5-5.jsonl`. They were made with [run_baseline.py](run_baseline.py), three passes of one
run per case, 4 at once (since then only its import lines were reformatted).
