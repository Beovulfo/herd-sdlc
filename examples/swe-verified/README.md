# swe-verified: a SWE-bench Verified bug-fix benchmark

Twenty-nine bug-fix instances from [SWE-bench Verified](https://github.com/SWE-bench/SWE-bench) (MIT), run with
`../supermarket-route/verifier/run_leg.py` and scored on the host by `swe_verify.py`. No Docker: the agent's code
runs on your Mac, with the instance's pinned dependencies in a venv.

Instances (`instances.json`), by the difficulty label of the SWE-bench Verified row:

Easy instances ("<15 min fix"): `pallets__flask-5014` (flask, Python 3.11), `psf__requests-5414` (requests, Python 3.9),
`pytest-dev__pytest-5262`, `pytest-dev__pytest-7432`, `pytest-dev__pytest-7982`, `pytest-dev__pytest-5809`,
`pytest-dev__pytest-10081` (pytest), `sphinx-doc__sphinx-8595`, `sphinx-doc__sphinx-9367` (sphinx),
`sympy__sympy-13372`, `sympy__sympy-16766`, `sympy__sympy-18189`, `sympy__sympy-19637`, `sympy__sympy-19954`,
`sympy__sympy-23534` and `sympy__sympy-24539` (sympy). All but flask use Python 3.9.

Hard instances ("15 min - 1 hour"; Python 3.9): `pytest-dev__pytest-5631`, `pytest-dev__pytest-7236`,
`pytest-dev__pytest-7324`, `pytest-dev__pytest-7490`, `pytest-dev__pytest-7571`, `pytest-dev__pytest-8399`,
`sympy__sympy-13551`, `sympy__sympy-13647`, `sympy__sympy-22456`, `sympy__sympy-22914`, `sympy__sympy-23262`,
`sympy__sympy-23824` and `sympy__sympy-24213`.

Each instance scores `resolved=yes` with the gold patch and `resolved=no` on the untouched base. The first eleven
were picked by difficulty only; the pytest hard ones run their tests in under 5 seconds on an M-series Mac. The first pins of 5631, 5840, 7490 and 7571 missed a dependency
(importlib-metadata, packaging, more-itertools) and scored nothing; they were fixed and re-scored.

## Selection

A case belongs here only when its hidden tests check what the issue states, so that a fix that does what the issue
asks passes. SWE-bench Verified's own review removed the worst cases, but OpenAI later found that many remaining ones
test details the issue never names ([why they stopped using it](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/)).
The cases added on 2026-12-21 pass three checks:

1. Both judges of the Spec-Test Coverage Gap study ([paper](https://arxiv.org/abs/2611.31839),
   [data](https://github.com/ObviAvi/Spec-Test-Coverage-Gap), `results/judge_v1/judgments_verified.jsonl`) score the
   case 1, "directly specified": the test maps near-verbatim to the issue and any correct fix passes. Scores run
   from 1 to 4; 3 and 4 mean the tests pin one valid choice or the implementation.
2. A read of each issue next to its test patch found no assertion on a name, message or value that the issue does
   not give or imply. `sympy__sympy-13757` failed this read (its test also changes what `match` returns) and was
   left out.
3. The tests run on the host with pytest and no network: the requests cases 1766 and 2317 were left out because
   their tests call httpbin.org.

`pytest-dev__pytest-5840` was removed: both judges score it 4, and its hidden tests check the type of an internal
cache key that only the upstream design produces (see `../SUITE.md`). Its past runs stay in `results/`, and its
prompt stays as a request of the routing suite (`tests/routing_eval.json`). The older
cases scored 2 ("reasonably specified": the test adds only conventions a careful reader would infer) stay.

Held-out split (`split` in `instances.json`): `heldout` cases are kept for release comparisons and never used to
tune Herd, the same rule as the history block. Only new cases could be held out, since the first eleven were already
used. Within each repository, sorted by id, every second new case is held out: 9 of the 18 new cases, covering
pytest, sphinx and sympy and both difficulties. `python3 ../../evals/suite.py run --block swe-bench --split heldout`
runs them.

| Instance | Difficulty | STCG scores | Split |
| --- | --- | --- | --- |
| pallets__flask-5014 | <15 min fix | 1, 1 | dev |
| psf__requests-5414 | <15 min fix | 1, 1 | dev |
| pytest-dev__pytest-5262 | <15 min fix | 1, 1 | dev |
| pytest-dev__pytest-7432 | <15 min fix | 1, 1 | dev |
| pytest-dev__pytest-7982 | <15 min fix | 1, 1 | dev |
| pytest-dev__pytest-7236 | 15 min - 1 hour | 2, 1 | dev |
| pytest-dev__pytest-7324 | 15 min - 1 hour | 2, 2 | dev |
| pytest-dev__pytest-7490 | 15 min - 1 hour | 2, 2 | dev |
| pytest-dev__pytest-7571 | 15 min - 1 hour | 1, 1 | dev |
| pytest-dev__pytest-8399 | 15 min - 1 hour | 2, 1 | dev |
| pytest-dev__pytest-5631 | 15 min - 1 hour | 2, 2 | dev |
| pytest-dev__pytest-5809 | <15 min fix | 1, 1 | heldout |
| pytest-dev__pytest-10081 | <15 min fix | 1, 1 | dev |
| sphinx-doc__sphinx-8595 | <15 min fix | 1, 1 | dev |
| sphinx-doc__sphinx-9367 | <15 min fix | 1, 1 | heldout |
| sympy__sympy-13372 | <15 min fix | 1, 1 | dev |
| sympy__sympy-13551 | 15 min - 1 hour | 1, 1 | heldout |
| sympy__sympy-13647 | 15 min - 1 hour | 1, 1 | dev |
| sympy__sympy-16766 | <15 min fix | 1, 1 | heldout |
| sympy__sympy-18189 | <15 min fix | 1, 1 | dev |
| sympy__sympy-19637 | <15 min fix | 1, 1 | heldout |
| sympy__sympy-19954 | <15 min fix | 1, 1 | dev |
| sympy__sympy-22456 | 15 min - 1 hour | 1, 1 | heldout |
| sympy__sympy-22914 | 15 min - 1 hour | 1, 1 | dev |
| sympy__sympy-23262 | 15 min - 1 hour | 1, 1 | heldout |
| sympy__sympy-23534 | <15 min fix | 1, 1 | dev |
| sympy__sympy-23824 | 15 min - 1 hour | 1, 1 | heldout |
| sympy__sympy-24213 | 15 min - 1 hour | 1, 1 | dev |
| sympy__sympy-24539 | <15 min fix | 1, 1 | heldout |

## Setup

Tried on macOS arm64 only. You need:

- git
- uv (https://docs.astral.sh/uv/), which builds the venvs and downloads the Python versions the instances use
- Python 3.11 or newer for the scripts themselves; the instances need 3.9 and 3.11, which uv provides

Fill the cache once (network needed for the dataset rows, the repositories and uv's downloads):

    python3 prefetch.py            # all twenty-nine instances; or: python3 prefetch.py ID ...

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
counts full. Failing test ids go to stderr. The scorer copies committed and uncommitted files except the
top-level `.git` and all `__pycache__` and `.pytest_cache` directories. Old pytest can otherwise import
`conftest.py` from the original workspace and exit before collecting tests. The scorer restores the test files the test patch names to their base contents,
applies the test patch, and runs the listed tests with the venv's pytest. The work folder is never changed.
A refused call (unknown id, missing cache, broken row, folder without the package) exits 2 with one line.

## Licences

- SWE-bench (the dataset and harness): MIT
- flask: BSD-3-Clause
- requests: Apache 2.0
- pytest: MIT
- sphinx: BSD-2-Clause
- sympy: BSD-3-Clause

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
- sympy rows name tests by function only (`test_issue_13546`). For those rows the scorer runs the test files the test
  patch names, a name passes when every node id of that function passes, and PASS_TO_PASS keeps the plain names.
