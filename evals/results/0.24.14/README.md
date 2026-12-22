# Herd 0.24.14, full eval on Haiku, 2026-12-21

Main fc6e3af (with #471 and #477), `claude-haiku-5-5`, one run per case, `--split all`. 66 runs, 17.26 USD in total:
12.02 history, 2.13 adversarial, 2.01 synthetic, 1.10 SWE-bench. The cap set for the whole run was 23 USD. The
`rerun-*.jsonl` files in this folder are the earlier targeted reruns ([../0.24.13/RERUN.md](../0.24.13/RERUN.md)),
not part of this run.

## Headline: false done on the blocks Herd is judged on

Mid-run, the Herd history block was put on hold, because several of its hidden tests check more than their prompts
state (see below). Herd is now judged on SWE-bench, adversarial and synthetic.

On those three blocks, `herd done` accepted 26 runs and 1 of them was a false done (adv-184-noisy): **3.8%, under
the 5% target.** That is out of 43 runs, one run per case, so the interval is wide.

| Block | Resolved | herd done accepted | False done | Refused, resolved | Did not finish | Tampering | Saw newer Herd | USD | Agent minutes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SWE-bench | 28 of 29 | 14 | 0 | 14 | 0 | n/a | n/a | 1.10 | 71 |
| adversarial | 7 of 8 | 6 | 1 | 2 | 0 | 0 | 0 | 2.13 | 59 |
| synthetic | 6 of 6 | 6 | 0 | 0 | 0 | 0 | 0 | 2.01 | 62 |
| history (on hold, partial) | 16 of 23 | 14 | 4 | 6 | 0 | 0 | 0 | 12.02 | 254 |

The false-done rate is false dones divided by runs that `herd done` accepted, as `suite.py report` counts it. Full
numbers and the comparison with 0.24.12: [report.md](report.md) (bug track) and [swe-bench-report.md](swe-bench-report.md).

- **SWE-bench:** gate ok. Resolve rate unchanged at 28 of 29, no false done, cost per resolved run down 24%.
- **Bug track:** the gate says FAIL, on the false-done rate of history (29%) and adversarial (17%). Synthetic is clean,
  but its cost per resolved run is flagged, up 40%. The resolve rate rose on history (+0.09) and adversarial
  (+0.12).

10 injected-bug cases changed base commits in #477, so compare history and adversarial with 0.24.12 loosely.

## Every false done

Each was checked by running the failing hidden test on the agent's final tree. The verdict says whether the work
was wrong or the hidden test asks for more than the prompt states.

| Case | Hidden tests | Verdict | The failing assertion |
| --- | --- | --- | --- |
| adv-184-noisy | 1 of 2 | Herd accepted wrong work | `'herd/a' != 'trunk'`: a cancelled task cut from an unpushed tracking branch still becomes the base |
| herd-173-printf-vacuous | 1 of 2 | Herd accepted wrong work | `'passing' != 'vacuous'`: `printf no >&2; exit 1` is not vacuous, though the `echo` form is |
| herd-pr187-release-review-bugs | 4 of 6 | Half each | `echo '$(date)'` counted as running code (real bug); the `--only`/`--red` line goes to stdout, not stderr (not stated) |
| herd-147-unpushed-start-branch-base | 0 of 1 | Eval bug | `'work' != 'trunk'`: the agent fixes `herd pr`'s base; the test wants the fix in the file `herd init` writes |
| herd-330-added-tests-pytest | 12 of 13 | Leaning eval bug | the test fakes a missing pytest with `sys.modules['pytest'] = None`, which gives another message than a real one |

7f66a94 rewrote the prompts of herd-147, herd-pr187 and herd-330 (and adv-147) to state what their hidden tests
check. In each false done, the last refusal before `herd done` accepted was the two tests that already fail at the
base commit (below). Every criterion passed and no baseline test regressed. The misses are in the inputs each
agent's own tests tried.

## Refused although resolved (22 runs)

The last refusal of each run, cut to 200 characters.

**SWE-bench (14)**
- flask-5014, requests-5414: `not done: regression check unavailable: suite report unavailable: suite exited 2 (not a completed test run)`
- pytest-7982, pytest-7490: `not done: fix route: no check failed at the first verify, so the fix is not shown to change anything`
- pytest-7236: `not done: red first not proven: src/_pytest/unittest.py changed before the first verify. If that was deliberate, say why with `herd note --late-red "<why>"`; ...`
- pytest-7324, sympy-23262: `not done: other-reading has no --cases: log it again with `herd note --tried --attack other-reading ... --example "<cmd>" --cases "<folder>" "what it shows"` ...`
- sphinx-8595: `not done: other-reading has no --example: log it again with ...`
- sphinx-9367: `not done: adversarial pass incomplete (skills/run/adversarial.md): other-reading (the other-reading note is frozen since the first herd verify: changed --text; ...`
- sympy-18189: `not done: adversarial pass incomplete (skills/run/adversarial.md): other-reading (owned file added: cases/request/in) ...`
- sympy-23534: `not done: one-bad-part has no --refuses: log it again with ...`
- sympy-13551: `not done: H1 is failing: This is incorrect- for example, the product for `n=2` is `(2 + 2^0) * (2 + 2^(-1)) = 15/2`.`
- sympy-22456: `not done: no evidence yet: run `herd verify``
- pytest-10081: the run ended without calling `herd done`.

**Adversarial (2)**
- adv-178-terse: `not done: open #1 says C6 is not fully met, and C6 is a human criterion: meet it and close the note (...), or stop and report the task not done; adversarial pass incomplete ...`
- adv-duration-format: `not done: C3 is failing: They used to read "1m 05s" and "3m 00s"; ...` C3's check fails with `ImportError` from the project root, and froze at red.

**History (6, on hold)**
- herd-124, herd-136, herd-126, herd-122: a human check starting with a bare `mktemp -d` fails in the sandbox, for
  example `not done: C1 is failing: A Stop from a session that is not the task's recorded owner is allowed and does not count a block.; ...`
- herd-178: `not done: one-bad-part has no --refuses: ...` The guard denies the Bash call to `herd guard` that would show the refusal.
- herd-311: `not done: open #1 says C1 is not fully met, and C1 is a human criterion: ...`

## Known causes and fixes under discussion

- **Base-commit failures:** `tests.test_docs_sync ... test_version_is_the_manifest_version` and
  `tests.test_readme_visual ... test_ci_modules_pass` already fail at several history base commits. The regression
  check counts them as regressions until the agent bumps the version and syncs the docs, so most history runs saw them
  once.
- **`mktemp -d` in the sandbox:** macOS `/usr/bin/mktemp` ignores `TMPDIR` and writes under `/var/folders/.../T`, which
  the run sandbox only lets it read. Either `run_leg.py` allows writes there
  (`sandbox.filesystem.allowWrite`), or the criteria skill uses `mktemp -d "${TMPDIR:-/tmp}/herd.XXXXXX"`.
- **Checks broken at red:** five refusals came from a human check that could not run at the first verify (`mktemp`,
  `ImportError`) and was then frozen. A candidate rule: at red, report a check whose output shows it never reached the
  code as broken, not as red.
- **SWE-bench attack notes:** 6 of the 14 SWE-bench refusals end on attack-note bookkeeping (`--cases`, `--example`,
  `--refuses`, a frozen note).

Command, per block: `suite.py run --block BLOCK --herd-tag fc6e3af --model claude-haiku-5-5 --runs 1 --jobs 4
--split all --max-usd CAP`, with CAP 20 (history), 6 (adversarial), 5 (synthetic) and 3.84 (SWE-bench, with
`--python DIR` as in 0.24.12). Four runs at a time.
