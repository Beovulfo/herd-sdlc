# S8: Model checking Herd's task lifecycle with TLA+

**Question:** does a small TLA+ model of Herd's own state find real problems, cheaply enough to justify an opt-in design check for user tasks (issue #430)?

**Answer:** yes. A 150-line model, checked by TLC in about 6 seconds for all nine configurations, found two problems the code has, one of them new, and showed that a fix already proposed for issue #417 was not enough. Both problems were then reproduced with the real CLI (issue #431).

## What is modelled

[`HerdLifecycle.tla`](../../../tests/tla/HerdLifecycle.tla) (now in `tests/tla/`, checked in CI) models one checkout at bd5003a: `herd init`, `verify`, `done`, `cancel`, `reopen`, and any project edit, run by two sessions (or a session and its subagents) over two tasks. `init` and `done` are two steps each, because the code checks first and writes later, with preflight and the whole regression suite in between. The state is the files that matter: `.herd/active`, each task's `task.toml`, `cancelled` and `evidence.md`, and whether the stored evidence matches the tree.

Four invariants:

| Invariant | Meaning |
| --- | --- |
| GuardCoversOpenTask | Every open task is the one `.herd/active` names, so the guard protects it |
| AtMostOneOpen | One checkout holds at most one open task |
| NoDoneOnCancelled | A cancelled task is never completed |
| NoStaleDone | `evidence.md` is written only while the evidence matches the tree |

Four `FIX_` constants each turn on one safeguard. The runner, now [`tests/tla/check.sh`](../../../tests/tla/check.sh), checks the code as it is (each invariant alone, so every violation shows), the fixed design, and the fixed design with each safeguard removed. The last step is the article's "break it on purpose": if removing a safeguard does not make TLC fail, the model is not checking what we think.

## Results

`TLA2TOOLS=/path/to/tla2tools.jar tests/tla/check.sh` (TLC 2026.12.16 for the spike; CI pins v1.7.4 with the same results). The spike named the first four rows `current-*`; the check names them `code-*`.

| Configuration | TLC result | States |
| --- | --- | --- |
| Code as is: GuardCoversOpenTask | violated | 41 |
| Code as is: AtMostOneOpen | violated | 41 |
| Code as is: NoDoneOnCancelled | violated | 149 |
| Code as is: NoStaleDone | holds | 4639 |
| All four fixes | holds | 1415 |
| Fixes without FIX_DONE_CANCELLED | NoDoneOnCancelled violated | 42 |
| Fixes without FIX_ACTIVE_CLEAR | GuardCoversOpenTask violated | 168 |
| Fixes without FIX_INIT_LOCK | GuardCoversOpenTask violated | 41 |
| Fixes without FIX_DONE_RECHECK | NoStaleDone violated | 45 |

## Findings

1. **Overlapping inits (new, issue #431).** Trace: init a checks, init b checks, both write. Reproduced: two `herd init --quick` runs 0.5 s apart in one checkout both exit 0; `.herd/active` names the second, the first task is open with no guard, and the second branch was cut from the first. Herd tells parallel sessions to use `--worktree`, so this needs two sessions in one folder, but nothing refuses it.
2. **Cancel during done (new race, issue #431).** Trace: done checks, cancel runs, done writes. Reproduced: `herd cancel` 1 s into `herd done`'s suite run; both exit 0 and the task has `stopped.json` and `evidence.md`.
3. **Done clears another task's guard (issue #417).** TLC's trace for "fixes without FIX_ACTIVE_CLEAR" is #417's reproduction step for step: done a, init b, done a again. #417 was filed from a code review the same day and I had read it before writing the model, so this confirms the model rather than proving TLC would have found it first.
4. **The model corrected my own fix.** The first "fixed" design refused done on a cancelled task only at done's check. TLC found the cancel-between-check-and-write trace at once (42 states). The fix now re-checks at the write, under a lock that cancel also takes.
5. **Edits during done are already safe.** The first model flagged a stale completion. A real run showed the code refuses it: `done_problems` re-reads freshness after the suite run. The model was corrected to include that, and removing it makes TLC fail, so the safeguard is load-bearing and needs a test that keeps it.

## Limits

- The model was written by hand from reading `herd.py`; a wrong reading gives a wrong model. Finding 5 was such a mistake, caught only by the real run, so traces must be reproduced before they become bugs.
- Two sessions and two tasks only, and no worktrees, reopen across worktrees, hooks or GitHub state. The fixed design also holds at three sessions and three tasks (162,957 distinct states, 4 s); the check uses two of each to keep traces short.
- It checks the design, not the code. The fixes in #431 still need ordinary tests.

## Cost

About an hour of agent time: reading the lifecycle code, writing the spec and the runner, and the two reproductions. TLC needs Java and `tla2tools.jar` from the [TLA+ releases](https://github.com/tlaplus/tlaplus/releases); neither ships with Herd. CI's `tla` job installs both and runs `tests/tla/check.sh` on every code change.

## Recommendation for issue #430

Go on to a measured trial, not a build. The method paid off on Herd's own state: two real bugs and one flawed fix in an hour. For user tasks, add one eval case with a concurrency design (a job queue with claim expiry) and compare a run with a design check against one without, before changing the skills. The two habits that mattered here should be part of any design check: run each invariant alone, and remove each safeguard to see the checker fail.
