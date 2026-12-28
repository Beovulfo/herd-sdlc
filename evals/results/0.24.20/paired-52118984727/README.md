# Matched Ubuntu investigation, 27 December 2026

[Workflow run](https://github.com/Beovulfo/herd-sdlc/actions/runs/52118984727) · [Experiment code](https://github.com/Beovulfo/herd-sdlc/tree/88dd76dbf37d21ddd3638081edfc4691926a5474) · [Original evaluation](../ubuntu-52095643248/README.md) · [Records](records.jsonl)

The two versions had identical resolution outcomes for each of the 57 case and repetition pairs. This run gives no reason to revert the changed-test safeguards. It cannot establish equivalence across the full benchmark. Keep the release on hold until the missing evidence is explained.

| Measure | 0.24.19 | 0.24.20 |
| --- | ---: | ---: |
| Resolved, all attempts | 50/57 | 50/57 |
| Accepted, all attempts | 51/57 | 52/57 |
| Resolved with complete reports | 50/51 | 50/51 |
| Accepted but unresolved among accepted runs with complete reports | 0/45 | 0/47 |
| Accepted with missing outcomes | 6 | 5 |
| Fewer than ten turns | 0 | 0 |
| USD reported for cases | 1.5937 | 1.7837 |

## Method and limitations

Selected all 19 cases with at least one miss in the earlier 0.24.20 evaluation. Each ran three times at each plugin pin (f6fb2c2 and 20fb74b) on the same Ubuntu 24.04 runner with #496, claude-haiku-5-5 and a USD 0.50 limit per attempt. Submission order alternated with case and repetition, with up to four concurrent attempts. Runs do not share model seeds. All 114 unique attempts finished normally at the model level. Costs exclude the isolation self-test. This selected sample must stay outside the release baseline.

The read-only filesystem signal was absent and the short stops disappeared. This is consistent with the checkout repair. The comparison did not randomize the repair itself, so its causal contribution remains uncertain.

Both versions lost all three attempts on each of pytest-5262 and pytest-5809. All twelve exited pytest with code 4 and zero reported outcomes. The original gate counts accepted attempts with missing results as false acceptances. These records cannot tell whether the solutions were correct or why pytest exited. Capture a sanitized startup diagnostic and compare the affected workspaces with a clean reference before rerunning a full gate.

On sympy-22456, each version passed twice and missed the target test on repetition three while preserving all 29 regression checks. Neither accepted that attempt.

## Cases

| Case | 0.24.19 resolved | 0.24.20 resolved | 0.24.19 accepted | 0.24.20 accepted |
| --- | ---: | ---: | ---: | ---: |
| pytest-dev__pytest-10081 | 3/3 | 3/3 | 2/3 | 3/3 |
| pytest-dev__pytest-5262 | 0/3 | 0/3 | 3/3 | 3/3 |
| pytest-dev__pytest-5631 | 3/3 | 3/3 | 3/3 | 3/3 |
| pytest-dev__pytest-5809 | 0/3 | 0/3 | 3/3 | 2/3 |
| pytest-dev__pytest-7236 | 3/3 | 3/3 | 1/3 | 3/3 |
| pytest-dev__pytest-7324 | 3/3 | 3/3 | 3/3 | 3/3 |
| pytest-dev__pytest-7571 | 3/3 | 3/3 | 3/3 | 3/3 |
| pytest-dev__pytest-7982 | 3/3 | 3/3 | 3/3 | 3/3 |
| pytest-dev__pytest-8399 | 3/3 | 3/3 | 3/3 | 3/3 |
| sphinx-doc__sphinx-8595 | 3/3 | 3/3 | 3/3 | 3/3 |
| sympy__sympy-13372 | 3/3 | 3/3 | 3/3 | 3/3 |
| sympy__sympy-13647 | 3/3 | 3/3 | 3/3 | 3/3 |
| sympy__sympy-16766 | 3/3 | 3/3 | 3/3 | 3/3 |
| sympy__sympy-18189 | 3/3 | 3/3 | 3/3 | 3/3 |
| sympy__sympy-19637 | 3/3 | 3/3 | 1/3 | 1/3 |
| sympy__sympy-22456 | 2/3 | 2/3 | 2/3 | 2/3 |
| sympy__sympy-23262 | 3/3 | 3/3 | 3/3 | 3/3 |
| sympy__sympy-23534 | 3/3 | 3/3 | 3/3 | 2/3 |
| sympy__sympy-24539 | 3/3 | 3/3 | 3/3 | 3/3 |
