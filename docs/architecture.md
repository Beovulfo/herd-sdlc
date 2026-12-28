# Architecture

How the pieces of Herd connect: the human, `herd supervise` outside the agent's session, the coding agent
(Claude Code or Codex with the Herd plugin), the `herd` CLI, its state in `.herd/tasks/<slug>/`, and the repository
with GitHub.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/architecture-dark.svg">
  <img src="../assets/architecture.svg" alt="Herd architecture: you, herd supervise, the coding agent with the Herd plugin, the herd CLI and its task records, the repository and GitHub">
</picture>

The diagrams are drawn by `assets/make_diagrams.py`: edit it and rerun it, never the SVG files. What each part does:

- **Human.** Writes the goal and success criteria (each with a check), may keep hidden acceptance tests in a folder
  outside the repository, and reviews the evidence and the pull request. Herd never merges.
- **`herd supervise`.** Launches `claude -p` or `codex exec` in its own process group and decides done afterwards
  from `done_problems()` (the rules `herd done` applies) and, with `--acceptance DIR --acceptance-cmd CMD`, from the
  hidden tests run in a temporary copy of the tree. `--attempts`, `--max-minutes` and `--max-cost` (Claude Code) or
  `--max-tokens` (Codex) bound the run; a retry gets `herd resume-brief` as its prompt. Each attempt is recorded in
  `supervise.json`. Exit codes: 0 complete, 1 incomplete, 2 usage, 3 cancelled, 4 stopped by a limit.
- **Coding agent.** The run skill drives the task. On Claude Code the `herd-designer` and `herd-builder` subagents
  run on the `[models]` design and build models. Hooks: preinit, guard, lint and the Stop record on both hosts, and
  the design hook (SubagentStop) on Claude Code. The Stop record never blocks: it appends one line to `stops.jsonl`
  when a turn ends while a task is active. The hook-free editions have no hooks; supervise is their fallback.
- **`herd` CLI and state.** `init`, `check`, `verify`, `done`, `status`, `reopen`, `cancel`, `pr` and `resume-brief`
  read and write `.herd/tasks/<slug>/`. `task.toml` is the agent's; everything else is Herd's, and the guard denies
  an agent's edits to it. At `herd done` the existing test suite runs once and any test that passed at the start
  must still pass ([regression gate](regression.md)).
- **Repository and GitHub.** Checks run in the working tree on the task's branch; `herd pr` pushes it and opens or
  updates the pull request through `gh`, ready only when CI is green.

Detail: [how it works](how-it-works.md), and [running unattended](how-it-works.md#supervising-an-unattended-run).

## Independent review

The host adapter matches the parent session, active task and reviewer ID. Claude Code reads the child transcript
at its expected location. Codex uses the final message in the stop event from the opted-in reviewer profile.

Herd snapshots the original criteria at launch and checks them again when the reviewer stops. The task's
`review.json` distinguishes a pending, unverified or stale review from a completed review that still applies.
If a criterion changes during review, the verdict becomes stale and supported findings remain obligations.

For each supported finding, add a distinct agent-proposed check named `R1` or `R2` and set `review_of` to the
original criterion ID. Run `herd verify`. A missing, reused, failing or zero-test check cannot satisfy the finding.
Without an independent reviewer, report self-review explicitly. See [Codex setup](codex.md#independent-review)
and [evaluation results](evals.md#11-results).
