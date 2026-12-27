Plugin bugs shown in the demo: herd status exits non-zero before init, failing command in the attack step (then re-record)

## Goal
The maintainer (2026-11-26): "in the gif of the video I see a red error message". The README demo (`assets/demo.gif`, recorded on 0.14.0 in #114) shows red error output:
1. Frame 55 (about 0m22s, panel "Intake"): the tool result of a pre-init status call is red, i.e. the command exited non-zero:
   `Design: here, in this session (its model matches sonnet)` / `Build: spawn herd:herd-builder with model haiku` / `no active task: run herd init <slug> "<goal>"` / `total 8`. A status query with no active task is a normal state, not an error: it should exit 0 (check how the skill calls it, and whether `total 8` is stray `ls` output).
2. About 1m26s ("Red first"): the expected failing test run shows as `Error: Exit code 1` in red. Red first is intended; decide whether the demo should show it as an expected failure (e.g. the check wrapper reports "6 failing, as expected before the build" with exit 0 in red-first mode) or keep it and say so in the caption. Do not hide real failures.
3. About 4m09s ("Break it"): `git diff; git status --short; git log --oneline | head -3; cat .herd/.gitignore` returns `Error: Exit code 1` in red (probably the last command failing). Find which part fails and fix the cause in the skill or herd CLI.
Fix the causes (not the recording), then re-record with `assets/demo/` (demo.tape, make_demo.py, start.sh) on the fixed version and update the caption. If a fix changes `plugin/`, the benchmark-before-merge rule applies. Coordinate with #115 (README rework, open): touch only the GIF, its caption line and `assets/demo/`.

## Success criteria
- check: unit test: `herd status` with no active task exits 0 and prints the hint
- check: the new demo.gif has no frame with a red "Error:" tool result (script that scans frames for the red error colour; quote its output), except an expected red-first failure if kept and labelled in the caption
- check: CI green; quick supermarket leg if plugin/ changed, no KPI worse

## When done
PR with --milestone "Launch: free marketing", Closes this issue; tag and release per the standing rule if the plugin version changes.

## Exact output (added for the eval: the hidden tests check this wording)
- `herd status` always prints the models line, before init too: `Models: design MODEL, build MODEL` (from `[models]` in herd.toml, fixed for the task at init).
- Before init, a session that will build in place prints `Build: here, in this session`.

## Behaviour the hidden tests check (added for the eval)

- Scope for the eval: the code fixes only. Re-recording the GIF and the CI items are not checked.
- `herd status` with no active task (no `.herd` folder, or an empty `.herd/tasks`) exits 0, prints nothing on stderr,
  and prints on stdout the `Design:` and `Build:` lines, the `Models:` line and `no active task: run herd init <slug>
  "<goal>"` (no backticks in this line). `herd status --json` with no task prints `null` and exits 0. Other commands,
  such as `herd verify`, still exit 1 with no task and name `herd init` on stderr.
- A herd.toml that does not parse makes `herd status` and `herd status --json` exit 1 with an error on stderr that
  names `herd.toml`, without a traceback.
- `herd init` (plain, `--quick`, or in a linked worktree) hides `.herd/` from git: it adds the line `.herd/` to the
  repository's `.git/info/exclude` (the common git dir, shared by linked worktrees) when the line is not there yet,
  so `git status --porcelain` and `git add -A` never show `.herd`. The line is never written twice, also when an init
  is refused or the line was added by hand.
- Several tasks with none active, or tasks in other worktrees, still exit 1 with the existing stderr message (`pass one of: t1, t2`, `t9 in PATH`) and no hint. `herd status SLUG` for an unknown slug keeps its own error, never the hint.
