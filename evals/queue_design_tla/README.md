# Eval queue_design_tla

`queue_design_tla` (scenario, 3 runs, proposed) is the design-check arm of the trial for issue #430. The fixture and
hidden tests are those of [`queue_design`](../queue_design/README.md). The prompt adds: write a small TLA+ spec of the
claim, lease and complete protocol (two workers, one job, a job charged at most once), add a criterion whose check runs
TLC on it, break the design on purpose once to see the checker fail, then write the code to the checked design.

The score is the same as `queue_design`. The detail names the `.tla` files and whether a criterion runs TLC, so a pass
without a spec shows up.

A live run needs Java on PATH and `HERD_TLA2TOOLS` set to `tla2tools.jar` from the
[TLA+ releases](https://github.com/tlaplus/tlaplus/releases). `live_env` copies the jar into the run's temporary
folder and sets `TLA2TOOLS` for the run; without either it refuses the run before anything starts.

    HERD_TLA2TOOLS=/path/to/tla2tools.jar python3 evals/run.py --eval queue_design_tla --herd-tag HEAD

Measured: not run yet.
