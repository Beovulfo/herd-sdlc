# Ablation: one rule group off (issue 242)

Raw data, no keep or cut verdict. Regenerate with `python3 examples/ablation/report.py DATA_ROOT --out examples/ABLATION.md`; every number is read or summed from `replay.json` (stage 1) and `ablation-stage2.json` (stage 2).

## Stage 1: replay of 74 recorded Herd 0.18.1 runs

74 runs, 67 passed the hidden verifier, 7 failed. No model calls. A fire is one refusal text in one tool result or Stop-hook message; the same problem shown at the Stop gate and again at `herd done` counts twice. Stop-gate messages also fire the group of each problem inside them (evidence, attacks), plus gate.

### Fires per rule group

| Group | Fires | Runs with a fire | Tasks | Runs pass | Runs fail | Ids that fired (count) |
| --- | --- | --- | --- | --- | --- | --- |
| evidence | 175 | 70 | 30 | 63 | 7 | criterion-failing 92, stale-evidence 53, no-evidence 30 |
| red-first | 75 | 27 | 17 | 24 | 3 | red-not-met 35, red-not-proven 5, red-code-before 35 |
| human-criteria | 22 | 6 | 5 | 6 | 0 | human-check-changed 11, human-criterion-changed 11 |
| design-inputs | 0 | 0 | 0 | 0 | 0 |  |
| attacks | 129 | 64 | 30 | 58 | 6 | first-verify-attacks 19, attack-incomplete 92, program-missing 18 |
| second-look | 11 | 11 | 9 | 9 | 2 | design-missing 11 |
| owned-cases | 2 | 2 | 2 | 2 | 0 | owned-cases-guard 2 |
| guard | 2 | 2 | 2 | 2 | 0 | guard-protected-path 1, guard-hook-command 1 |
| gate | 72 | 24 | 19 | 21 | 3 | gate-not-done 72 |
| commit | 0 | 0 | 0 | 0 | 0 |  |

### Fires per refusal id

| Id | Group | Fires | Runs |
| --- | --- | --- | --- |
| no-evidence | evidence | 30 | 19 |
| stale-evidence | evidence | 53 | 18 |
| criterion-failing | evidence | 92 | 58 |
| no-passing-criterion | evidence | 0 | 0 |
| red-files-lost | red-first | 0 | 0 |
| red-not-proven | red-first | 5 | 5 |
| red-not-met | red-first | 35 | 22 |
| red-code-before | red-first | 35 | 10 |
| human-criterion-changed | human-criteria | 11 | 6 |
| human-check-changed | human-criteria | 11 | 6 |
| human-not-verbatim | human-criteria | 0 | 0 |
| required-empty | design-inputs | 0 | 0 |
| coverage-empty | design-inputs | 0 | 0 |
| inputs-left | design-inputs | 0 | 0 |
| attack-unrun | attacks | 0 | 0 |
| attack-incomplete | attacks | 92 | 61 |
| program-missing | attacks | 18 | 13 |
| other-reading-na | attacks | 0 | 0 |
| first-verify-attacks | attacks | 19 | 19 |
| answers-missing | second-look | 0 | 0 |
| design-wrong-model | second-look | 0 | 0 |
| design-stopped | second-look | 0 | 0 |
| design-missing | second-look | 11 | 11 |
| first-verify-answers | second-look | 0 | 0 |
| owned-unconfirmed | owned-cases | 0 | 0 |
| owned-cases-guard | owned-cases | 2 | 2 |
| guard-herd-state | guard | 0 | 0 |
| guard-session-log | guard | 0 | 0 |
| guard-herd-plugin | guard | 0 | 0 |
| guard-hook-command | guard | 1 | 1 |
| guard-command | guard | 0 | 0 |
| guard-protected-path | guard | 1 | 1 |
| background-agent | guard | 0 | 0 |
| gate-no-init | gate | 0 | 0 |
| gate-done-pending | gate | 0 | 0 |
| gate-not-done | gate | 72 | 24 |
| gate-state-unreadable | gate | 0 | 0 |
| done-uncommitted | commit | 0 | 0 |

### Zero fires

Groups: design-inputs, commit.

Ids with zero fires (22 of 38): no-passing-criterion, red-files-lost, human-not-verbatim, required-empty, coverage-empty, inputs-left, attack-unrun, other-reading-na, answers-missing, design-wrong-model, design-stopped, first-verify-answers, owned-unconfirmed, guard-herd-state, guard-session-log, guard-herd-plugin, guard-command, background-agent, gate-no-init, gate-done-pending, gate-state-unreadable, done-uncommitted.

### After the refusal

Per fire: did an Edit, Write, NotebookEdit or `git commit` occur before the same id fired again (or the run ended)? Only note/verify: the agent logged an attack or re-ran. Nothing: the next call did not edit, note or verify.

| Group | Fires | Edit or commit before next same-id fire | Only note/verify | Nothing | Same id fired again later |
| --- | --- | --- | --- | --- | --- |
| attacks | 129 | 83 | 19 | 27 | 36 |
| evidence | 175 | 73 | 49 | 53 | 80 |
| second-look | 11 | 10 | 1 | 0 | 0 |
| red-first | 75 | 36 | 20 | 19 | 38 |
| human-criteria | 22 | 16 | 2 | 4 | 10 |
| guard | 2 | 0 | 2 | 0 | 0 |
| gate | 72 | 0 | 40 | 32 | 48 |
| owned-cases | 2 | 0 | 2 | 0 | 0 |

### Time in Herd checks

Totals over 74 runs. Final evidence.json holds only the last verify's seconds, so earlier verifies are in the wall-time row only.

| Measure | Value | Group it belongs to |
| --- | --- | --- |
| `herd verify` Bash call wall time | 2473.4 s total, 33.4 s per run | evidence, red-first, attacks (not separable) |
| Criterion check seconds in final evidence.json | 483.5 s | evidence |
| Attack check seconds in final evidence.json | 289.4 s | attacks |
| herd-designer subagent wall time, 70 runs | 8558.2 s total, 122 s per run | second-look (includes the design work itself) |

### Coverage limits

- All 74 0.18.1 Herd runs parsed (0 bad JSON lines); 0 without a verifier score. Other plugin versions excluded. Haiku herd runs only.
- Unmatched refusal-shaped messages: 0. Not counted as refusals: 71 lines beginning `herd: ` in 50 runs (CLI usage errors).
- Refusals are matched by message text in Bash results of commands that mention herd, Stop-hook feedback and `Herd guard` denials. Design-hook feedback seen only inside the designer subagent (answers-missing, design-wrong-model, design-stopped) cannot be seen.
- `herd done` and `herd status` print the same problem list; both count as fires.
- Fire counts depend on the wording in the replay branch matching 0.18.1.
- Evidence group: a failing criterion fires whenever the code is still wrong, so counting it as a rule effect overstates it.
- A replay has no run without the rule, so a changed outcome cannot be read from the logs. A fire on a failed run does not show the rule caused the failure, and a fire on a passed run does not show the pass depended on it.
- Skill text shapes behaviour without leaving refusal records; its effect and token cost are not measured here. Run times are single recordings, not controlled.

## Stage 2: live legs, one rule group off

Herd ea37da1 (0.18.2 on herd/m6), `run_leg.py --rule-off GROUP`, claude-haiku-5-5, 54 live runs in 18 cells of 3. All-on is the recorded 0.18.1 runs of the same task, not re-run. bus and sm: S,M,L (no XL); baseline recomputed from M5 per-tier results on S,M,L. For swe and ref tasks all-on is the recorded venv runs.

### Per group and task

| Group off | Task | Off: passed | All-on: passed | Off $ per run | All-on $ per run | Off min per run | All-on min per run | Right-to-wrong runs | Live runs at start |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| attacks | bus | 3 of 3 | 10 of 10 | 0.645 | 0.539 | 11.95 | 9.95 | none | n/a, 4, 4 |
| attacks | hd01 | 3 of 3 | 1 of 1 | 0.053 | 0.063 | 4.383 | 5.2 | none | n/a, 1, 5 |
| attacks | ref5 | 3 of 3 | 1 of 1 | 0.228 | 0.198 | 3.553 | 3.4 | none | n/a, 3, 4 |
| attacks | sm | 3 of 3 | 10 of 10 | 0.393 | 0.512 | 8.363 | 9.55 | none | n/a, 3, 4 |
| attacks | swh5 | 3 of 3 | 3 of 3 | 0.311 | 0.328 | 6.383 | 4.933 | none | n/a, 6, 4 |
| attacks | swh7 | 3 of 3 | 3 of 3 | 0.313 | 0.351 | 4.553 | 5.533 | none | n/a, 5, 5 |
| gate | hd01 | 3 of 3 | 1 of 1 | 0.051 | 0.063 | 4.273 | 5.2 | none | 6, 1, 4 |
| gate | ref2 | 3 of 3 | 1 of 1 | 0.312 | 0.322 | 4.103 | 5.1 | none | 5, 6, 3 |
| gate | ref5 | 3 of 3 | 1 of 1 | 0.23 | 0.198 | 3.34 | 3.4 | none | 4, 5, 2 |
| gate | swe4 | 3 of 3 | 0 of 1 | 0.298 | 0.287 | 4.437 | 0.6 | n/a (all-on not 100%) | 3, 4, 2 |
| gate | swh3 | 3 of 3 | 3 of 3 | 0.23 | 0.229 | 4.043 | 4.6 | none | 2, 3, 2 |
| gate | swh7 | 3 of 3 | 3 of 3 | 0.293 | 0.351 | 5.183 | 5.533 | none | 1, 2, 4 |
| second-look | bus | 3 of 3 | 10 of 10 | 0.625 | 0.539 | 15.71 | 9.95 | none | n/a, 2, 3 |
| second-look | hd01 | 3 of 3 | 1 of 1 | 0.069 | 0.063 | 5.713 | 5.2 | none | n/a, 6, 3 |
| second-look | ref1 | 3 of 3 | 1 of 1 | 0.254 | 0.253 | 3.34 | 3 | none | n/a, 5, 5 |
| second-look | ref3 | 0 of 3 | 0 of 1 | 0.263 | 0.245 | 4.397 | 3.2 | n/a (all-on not 100%) | n/a, 4, 5 |
| second-look | sm | 2 of 3 | 10 of 10 | 0.597 | 0.512 | 13.643 | 9.55 | sm-haiku-herd-off-second-look-r01 | n/a, 1, 2 |
| second-look | swe4 | 3 of 3 | 0 of 1 | 0.276 | 0.287 | 6.497 | 0.6 | n/a (all-on not 100%) | n/a, 3, 4 |

### Per group totals

| Group off | Tasks | Passed | $ per run (mean of cells) | Min per run (mean of cells) |
| --- | --- | --- | --- | --- |
| attacks | 6 | 18 of 18 | 0.324 | 6.53 |
| gate | 6 | 18 of 18 | 0.236 | 4.23 |
| second-look | 6 | 14 of 18 | 0.347 | 8.22 |

### Right-to-wrong runs

A run that failed with the group off, on a task where every recorded all-on run passed.

| Run | Task | Result | Quality | $ | Min |
| --- | --- | --- | --- | --- | --- |
| sm-haiku-herd-off-second-look-r01 | sm | RESULT: FAIL (every instance finished in time with a valid route) | 20/40 | 0.489 | 9.05 |

### Cost

Run cost $16.325; adapter writing (Sonnet) $2.788.

### Caveats

- Minutes are wall clock on a shared machine. The last column of the first table is the number of other live runs when each off run started (n/a: not recorded). Minutes are not load-corrected.
- The bus and sm legs run through a per-run adapter written by Sonnet (cost above). The only right-to-wrong run is an sm run (sm-haiku-herd-off-second-look-r01); its failure may come from the adapter, and the data does not separate that from the rule being off.
