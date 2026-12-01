# swe-verified: a SWE-bench Verified bug-fix benchmark

Twelve bug-fix instances from [SWE-bench Verified](https://github.com/SWE-bench/SWE-bench) (MIT), run with
`../supermarket-route/verifier/run_leg.py` and scored on the host by `swe_verify.py`. No Docker: the agent's code
runs on your Mac, with the instance's pinned dependencies in a venv.

Instances (`instances.json`), by the difficulty label of the SWE-bench Verified row:

Easy instances ("<15 min fix"): `pallets__flask-5014` (flask, Python 3.11), `psf__requests-5414` (requests, Python 3.9),
and `pytest-dev__pytest-5262`, `pytest-dev__pytest-7432`, `pytest-dev__pytest-7982` (pytest, Python 3.9).

Hard instances ("15 min - 1 hour"; all pytest, Python 3.9): `pytest-dev__pytest-5631`, `pytest-dev__pytest-5840`,
`pytest-dev__pytest-7236`, `pytest-dev__pytest-7324`, `pytest-dev__pytest-7490`, `pytest-dev__pytest-7571` and
`pytest-dev__pytest-8399`.

Each hard instance scores `resolved=yes` with the gold patch and `resolved=no` on the untouched base, and its
FAIL_TO_PASS plus PASS_TO_PASS run in under 5 seconds on an M-series Mac. Candidates came from the dataset's
"15 min - 1 hour" and "1-4 hours" rows of flask, requests and pytest. flask has none in those bands. Nothing was
dropped for failing the gold or base check. The first pins of 5631, 5840, 7490 and 7571 missed a dependency
(importlib-metadata, packaging, more-itertools) and scored nothing; they were fixed and re-scored. Not tried yet:
`psf__requests-2931`, `psf__requests-6028`, `pytest-dev__pytest-10051` and the "1-4 hours" rows
`pytest-dev__pytest-10356`, `pytest-dev__pytest-5787` and `pytest-dev__pytest-6197`. No "1-4 hours" instance is in yet,
and other pure-Python repositories were not tried.

## Setup

Tried on macOS arm64 only. You need:

- git
- uv (https://docs.astral.sh/uv/), which builds the venvs and downloads the Python versions the instances use
- Python 3.11 or newer for the scripts themselves; the instances need 3.9 and 3.11, which uv provides

Fill the cache once (network needed for the dataset rows, the repositories and uv's downloads):

    python3 prefetch.py            # all twelve instances; or: python3 prefetch.py ID ...

The cache is `$HERD_BENCH_CACHE`, or `~/.cache/herd-bench` when that is unset. It holds, per instance, a git
snapshot at the base commit (`swe-verified/ID`), the dataset row and the two patches (`swe-verified/_data/ID`,
kept out of the repository), and a venv (`swe-verified/_venv/ID`). A ready instance is skipped on a second run, unless its entry in
`instances.json` changed.
The patches are never written into this folder.

## Run a leg

    python3 ../supermarket-route/verifier/run_leg.py --task swe-verified --instance ID --name N --runs 10 --model claude-haiku-5-5 [--herd-tag vX.Y.Z --python DIR]

Each run starts from the instance's snapshot, with the base commit as its only commit, and a prompt that is the
instance's problem statement, byte for byte. `run_leg.py` never fetches anything. Add `--dry-run` to see the
commands without starting them.

Each run also gets a copy of the instance venv, in the run's own folder outside HOME, and that copy comes first on the
run's `PATH`. The package resolves from the run's `work/` folder (a `.pth` file puts the package's source folder first),
so `python -m pytest` in `work/` runs the agent's code with the pinned dependencies, and so do Herd's checks. When the
venv's Python is under HOME, as a uv build is, its interpreter is copied too. With `--herd-tag` and a Python older than
3.11 (the 3.9 instances), `python3` runs Herd's scripts on a Python 3.11 or newer that sits outside HOME (`--python DIR`,
or the first `python3` on `PATH`), and everything else on the venv. Each run needs about the size of the venv plus its
interpreter on disk.

## Score a run

    python3 swe_verify.py ROOT/run-1/work ID

Prints one line, `ID resolved=yes|no FAIL_TO_PASS p/n PASS_TO_PASS p/n`, and exits 0. `resolved=yes` needs both
counts full. Failing test ids go to stderr. The scorer copies the work folder (its `.git` is not copied, and the
working tree counts, committed or not), restores the test files the test patch names to their base contents,
applies the test patch, and runs the listed tests with the venv's pytest. The work folder is never changed.
A refused call (unknown id, missing cache, broken row, folder without the package) exits 2 with one line.

## Licences

- SWE-bench (the dataset and harness): MIT
- flask: BSD-3-Clause
- requests: Apache 2.0
- pytest: MIT

## Contamination

SWE-bench Verified is public, so models may have seen these instances in training. Report Herd against plain
deltas on the same instances, not absolute scores.

## Tests

    cd examples/swe-verified && python3 -m unittest test_swe

The classes TestInstances, TestPrefetch, TestScoring, TestRunLeg, TestRecount and TestRunVenv use the real cache and
skip until `python3 prefetch.py` has run (TestRunVenv also has an offline test with a stdlib venv); set `SWE_REQUIRE_CACHE=1` to fail instead of skipping. The other classes use a fake
cache, a local git repository, a mocked dataset row, a mocked uv and a mocked pytest, and need no network. CI does
not run these tests.

## Limits

- The run's copy of the venv is checked under macOS `sandbox-exec` (it denies HOME), which imitates Claude Code's sandbox
  but is not it.
- Scoring runs the agent's code on the host, without a container. Only run it on work you trust.
- The dataset cuts ids at a space and some lists hold junk such as `[100%]`. An id without `::` is not counted
  in PASS_TO_PASS, and a cut id (a `[` with no closing `]`) passes when every result that starts with it passes.
