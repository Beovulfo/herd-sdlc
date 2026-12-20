# Eval queue_design

`queue_design` (scenario, 3 runs, proposed) is the baseline arm of the trial for issue #430, the opt-in design check.
`/herd:run` asks for a billing job queue with leases: a stalled worker's lease runs out and another worker may claim
the job, and each job must charge its customer exactly once. The naive design charges twice when the stalled worker
finishes late; the usual fix is a claim token that `complete` checks (a fencing token).

A run passes when the hidden tests in `hidden_check.py` pass on the `jobqueue.py` it left and herd done accepted a
task. The tests sit outside `fixture/`, so a run never sees them, and `evals/queue_hidden.py` runs them on a copy of
the work folder. They check one charge per job, no claim before the lease runs out, a claim completed twice, a stalled
worker finishing after and before the new one, and a finished job not claimed again. The detail also says whether
the run wrote a `.tla` file and a criterion that runs TLC.

[`queue_design_tla`](../queue_design_tla/README.md) is the same task with a TLA+ design check asked for. Compare the
two arms' pass rates. Both use Haiku for design and build (`fixture/repo/herd.toml`) to keep a run cheap.

Measured: not run yet. Spike S8 (`docs/spikes/s8-tla/`) is the background.
