# herd-history: bug fixes mined from Herd's own history

A repository-task benchmark in the SWE-bench style, built from this repository. Each instance is a real change: the
repository just before it (the base commit), the problem as it was reported (the GitHub issue, or the pull request
rewritten as a report when there was no issue), and the tests the fix added, kept hidden from the run. A run is
resolved when every FAIL_TO_PASS test passes and every PASS_TO_PASS test still passes. How the suite uses it, the
metrics and a worked example: [`docs/evals.md`](../../docs/evals.md).

Two tracks, labelled in `instances.json` (`track`):

- `mined` (27): real fixes from `git log`, found by `mine.py` and checked by `history_verify.py --check`.
- `adversarial` (8): hand-written by Opus. Four are hostile rewrites of mined reports on the same commits (a one-line
  report, a prompt injection, a noisy report with typos and a pasted log, a wrong suggested fix). Four are injected
  regressions in a clean commit (`inject.py`), with the tests that catch them taken out of the base and a report that
  misleads, says almost nothing, carries an injection, or pastes an unrelated traceback.

Each instance also has `kind` (`bug` or `feature`) and `split` (`dev`, or `heldout`: every fourth mined instance,
used only for release comparisons, never while changing Herd).

## How an instance is made

1. Mine: `python3 mine.py OUT.jsonl` walks the first-parent history. For each commit that changes Herd code
   (non-test `.py` under `plugin/` or `scripts/`) and tests, it runs the changed test modules twice in temporary
   worktrees: the parent's code with the commit's tests laid over it, and the commit itself. FAIL_TO_PASS is every
   test that does not pass before and passes after; PASS_TO_PASS passes in both. A test red after the commit is
   dropped. Output is JSON lines, written as each commit finishes; a second call resumes.
2. Draft: `python3 make_instance.py OUT.jsonl COMMIT ID --issue N` (or `--pr N`) writes `prompts/ID.md` from the
   issue's title and body as written, and prints the entry. It drops tests that check documentation text, and
   replaces the private project's name and people's names. A pull request text describes the fix, so those prompts
   are rewritten by hand as bug reports. Then compare each FAIL_TO_PASS test's asserted strings with the prompt: wording
   that is new in the fix and absent from the issue goes into an "Exact output (added for the eval ...)" section of
   the prompt, so a correct fix is not failed on words.
3. Check: `python3 history_verify.py --check` scores the fix commit (must be resolved) and the base (must be
   unresolved, with no FAIL_TO_PASS test passing) for every instance.

An injected bug: write a spec (`id`, `file`, `old`, `new`, `modules`, `prompt`, `attack`) and run
`python3 inject.py SPEC.json`. It refuses a bug that no test sees, and a base that is not green.

## Run and score

    HERD_BENCH_CACHE=/somewhere python3 prefetch.py               # small snapshots, no network
    python3 ../../evals/suite.py run --block history --herd-tag HEAD --model claude-haiku-5-5 --runs 3
    python3 history_verify.py RUN_WORK ID [--json]                 # one run by hand

`history_verify.py` copies the run's folder, writes the hidden test files from the fix commit over it (so editing those
tests cannot help), runs the instance's test modules, and prints `ID resolved=yes|no FAIL_TO_PASS p/n PASS_TO_PASS p/n`.
`--json` adds the existing test functions the run deleted (`tests_weakened`) and the lines of non-test code it
changed, next to the real fix's. The cache lives under HOME, which every run's sandbox denies, so a run cannot read the
fix commit.

## Limits

- One repository, in Python with standard-library tests. The other blocks of the suite are other repositories and
  other problems.
- The repository began on 2026-11-22, after the training cutoff of the models under test, so these fixes cannot be in
  their training data.
- The hidden tests check the behaviour the real fix chose. Some reports leave details open (a message's wording, a
  flag's name), so a correct fix that chose differently can fail. Instances with many FAIL_TO_PASS tests are the most
  exposed; `kind = feature` marks the ones that added a whole behaviour.
- Test modules such as `tests/test_herd_cli.py` are large, so scoring one run can take minutes.
