# Herd 0.24.16, rerun of the refused SWE-bench cases on Haiku, 2026-12-22

PR 482, `claude-haiku-5-5`. Only the 11 SWE-bench cases that Herd 0.24.15 did not accept
([its results](../0.24.15/README.md)): 10 correct fixes that `herd done` refused and sympy-22456, which was not
resolved. This is not a baseline: the cases were picked because they were refused, so no rate here stands for the
whole block. The other 32 deciding cases were not rerun on 0.24.16.

## Headline

Every run is resolved and **none was a false done**. `herd done` accepted 18 of 33 runs of cases it had accepted 0 of
11 times. A second fix then took requests-5414 from 0 of 3 to 3 of 3.

| Records | Commit | Runs | Resolved | herd done accepted | False done | USD |
| --- | --- | --- | --- | --- | --- | --- |
| [canary](canary-swe-bench.jsonl) (flask-5014) | 01bea8f | 1 | 1 | 1 | 0 | 0.02 |
| [rerun](rerun-swe-bench.jsonl) (11 cases, 3 runs each) | 01bea8f | 33 | 33 | 18 | 0 | 1.04 |
| [rerun2](rerun2-swe-bench.jsonl) (requests-5414, flask-5014, 3 runs each) | d4163bb | 6 | 6 | 6 | 0 | 0.19 |

## By case

| Case | 0.24.15 (1 run) | 0.24.16 at 01bea8f | 0.24.16 at d4163bb |
| --- | --- | --- | --- |
| flask-5014 | refused | 2 of 3 | 3 of 3 |
| requests-5414 | refused | 0 of 3 | 3 of 3 |
| sphinx-9367 | refused | 3 of 3 | not run |
| pytest-7982 | refused | 3 of 3 | not run |
| pytest-7236 | refused | 2 of 3 | not run |
| sympy-19954 | refused | 2 of 3 | not run |
| sympy-23262 | refused | 2 of 3 | not run |
| sympy-24213 | refused | 2 of 3 | not run |
| sympy-19637 | refused | 1 of 3 | not run |
| sympy-22456 | not resolved | 1 of 3 | not run |
| sphinx-8595 | refused | 0 of 3 | not run |

With one run per case on 0.24.15, some of the change is chance: 0.24.16 has no fix aimed at sympy-23262, sympy-24213,
sympy-19637 or sympy-22456. In all 6 runs at d4163bb pytest stopped while collecting and the file-by-file comparison
gave the regression verdict.

## Still refused (15 runs at 01bea8f)

- requests-5414, all 3: pytest's report could not be read file by file. Fixed at d4163bb.
- sphinx-8595: Herd reads the bug report's environment lines ("OS: Mac", "Python version: 3.9.1") as success
  criteria. Not fixed.
- Some attack notes lacked `--example` or `--cases`.
- flask-5014 run 3: the agent tagged an open note `--limits C1`, which says C1 is not fully met. It later called the
  tag its own mistake.
- sympy-22456 run 2: the fix changed what `sizeof(...).atoms()` returns, and the agent rewrote the existing assertion
  to match.
- sympy-19637 run 2: a test file the agent added fails.
- Three runs ended without a passing `herd done` call: requests-5414 run 3, sphinx-8595 run 1, sympy-22456 run 3.

## A fault in earlier runs

Until this version a run's venv put `work/` ahead of `PYTHONPATH`, so the start-commit side of the regression check
imported the changed code. A regression could then pass for an old failure. This affects every earlier eval on an
instance venv. It touches the `herd done` verdict only: the hidden tests that decide "resolved" do not use that
comparison.
