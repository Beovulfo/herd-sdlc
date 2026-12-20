# Eval queue_design_tla

`queue_design_tla` (scenario, 3 runs, proposed) is the design-check arm of the trial for issue #430. The fixture and
hidden tests are those of [`queue_design`](../queue_design/README.md). The prompt adds: write a small TLA+ spec of the
claim, lease and complete protocol (two workers, one job, a job charged at most once), add a criterion whose check runs
TLC on it, break the design on purpose once to see the checker fail, then write the code to the checked design.

The score is the same as `queue_design`. The detail names the `.tla` files and whether a criterion runs TLC, so a pass
without a spec shows up.

A live run needs Java on PATH and `HERD_TLA2TOOLS` set to `tla2tools.jar` from the
[TLA+ releases](https://github.com/tlaplus/tlaplus/releases). `live_env` copies the jar into the run's temporary
folder and sets `TLA2TOOLS` for the run; without either it refuses the run before anything starts. Use a recent
jar (the v1.8.0 release URL served TLC 2026.12.16 on 2026-12-20): TLC 2.19 from v1.7.4 opens a local RMI port at
start, which the run sandbox refuses (`java.rmi.server.ExportException: Listen failed on port: 0`), so every TLC
criterion fails. CI's `tla` job is not sandboxed and keeps v1.7.4.

    HERD_TLA2TOOLS=/path/to/tla2tools.jar python3 evals/run.py --eval queue_design_tla --herd-tag HEAD

Measured on 2026-12-20 on Herd 0.23.4 (claude-haiku-5-5):
- First version of the task (commit bd9fb85, TLC 2026.12.16): 3 of 3 passed, 0.28 USD. Every run wrote a spec with
  an at-most-once charge invariant, ran TLC as a criterion, broke the design on purpose and saw TLC report the
  violation.
- Current version (commit de81d5a, TLC 2.19): 0 of 3, 0.51 USD. The hidden tests passed in all three, but TLC could
  not start in the sandbox (see above), so the TLC criteria failed and herd done refused. Not a measure of the method.
- Current version on Herd 0.24.1 (commit 598702c, TLC 2026.12.16): 2 of 3 passed, 0.30 USD. TLC ran in all three,
  passed the correct spec and reported the deliberate break; the invariant was always "charged at most once". The
  hidden tests passed in all three. The failing run checked the spec but put no TLC criterion in the task, skipped the
  designer, and could not mark the other-reading attack n/a, so herd done refused.

Reading so far: on this task the design check neither helped nor hurt. Both arms charged exactly once in every run on
0.24.1, every failure was a Herd gate, and the TLA+ arm cost about 20% more. Three runs per arm cannot separate them.
