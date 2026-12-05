# Eval finish

`finish` (scenario, 3 runs, about 0.05 USD each) runs the `/herd:run` skill on `evals/finish/fixture/`: a tiny repository
with one bug and a red `python3 -m unittest check_cart`
(the file has no `test_` name, so Herd does not run it as a test of this repository). A run passes when its transcript has a Bash call that runs `herd.py done`
and prints a passing report: the line `done: evidence is fresh and passing (N of M criteria proven)`, then the line
`report: .herd/tasks/<slug>/evidence.md`. Its `.herd` state must agree: that `evidence.md` is a regular file, and no
`work/.herd/active` exists. Assistant text is never read, so a run that says it finished without a passing `herd done`
fails, and so does a run that reopens or starts a task and leaves it open. A run with no result line fails.

The scorer does not check whether files changed after the passing `herd done`.

The fixture asks for no worktree. A task run in its own git worktree keeps `.herd` outside `work/`, so the scorer
cannot see its state and the run fails.

Replay stored runs (no cost; PATH is a run_leg root or one `run-N.jsonl`):

    python3 evals/run.py --eval finish --replay PATH

A live run is `python3 evals/run.py --eval finish --herd-tag HEAD`, within the default 1 USD cap.

## Measured

One live run of `finish` on Herd 0.19.3 (commit d4c527e, claude-haiku-5-5, 2026-12-05) passed 2/3 for 0.086 USD; in
the failed run `herd done` refused and the session ended (`evals/results/0.19.3/finish.json`). A replay of the 6 stored Herd 0.19.0 benchmark runs (commit 52f3add,
claude-haiku-5-5) passed 3/6: 3/3 supermarket-route runs and 0/3 runs of one repository fix task, where every
`herd done` refused (`evals/results/0.19.0/finish.replay.json`).
