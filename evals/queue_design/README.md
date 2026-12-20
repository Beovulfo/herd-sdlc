# Eval queue_design

`queue_design` (scenario, 3 runs, proposed) is the baseline arm of the trial for issue #430, the opt-in design check.
`/herd:run` asks for a billing job queue with renewable leases and a payment provider that ignores a repeated key and
can fail before or after taking the money. A stalled worker's lease runs out and another worker may claim the job, and
each job must charge its customer exactly once. Two designs that look right charge twice: one that does not check the
claim on renew and complete (no fencing token), and one that keys the charge by claim instead of by job, so a retry by
another worker after a timeout is a new charge.

A run passes when the hidden tests in `hidden_check.py` pass on the `jobqueue.py` it left and herd done accepted a
task. The tests sit outside `fixture/`, so a run never sees them, and `evals/queue_hidden.py` runs them on a copy of
the work folder. They check one charge per job, no claim before the lease runs out, renewal, a stale renewal, a stalled
worker finishing after and before the new one, a timeout after the money was taken, a failure before it, a finished
job not claimed or renewed, and two jobs charging their own customers. The detail also says whether
the run wrote a `.tla` file and a criterion that runs TLC.

[`queue_design_tla`](../queue_design_tla/README.md) is the same task with a TLA+ design check asked for. Compare the
two arms' pass rates. Both use Haiku for design and build (`fixture/repo/herd.toml`) to keep a run cheap.

Measured on 2026-12-20 on Herd 0.23.4 (claude-haiku-5-5):
- First version of the task (leases only, no renewal or provider failures, commit bd9fb85): 3 of 3 passed, 0.20 USD.
  The task was too easy to compare the arms, so it was made harder.
- Current version (commit de81d5a): 2 of 3 passed, 0.22 USD. The failing run let a finished job be renewed
  (`test_a_finished_job_is_not_claimed_or_renewed`). Spike S8 (`docs/spikes/s8-tla/`) is the background.
- Current version on Herd 0.24.1 (commit 598702c): 2 of 3 passed, 0.25 USD. The hidden tests passed in all three; the
  failing run never spawned the designer, so herd done refused ("no design.json from a herd-designer").
