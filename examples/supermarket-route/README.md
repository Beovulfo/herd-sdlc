# Example: a supermarket route optimizer

One benchmark: the same prompt, given 6 times each to four arms (Claude Sonnet 5.5 and Claude Haiku 5.5, each with Herd 0.3.1 and with no workflow). Start with [`BENCHMARK.md`](BENCHMARK.md).

![Animation of one basket: list-order route against the optimized route](images/simulation.svg)

| | |
| --- | --- |
| [`BENCHMARK.md`](BENCHMARK.md) | method, results with mean and standard deviation, cost, failure analysis, limits |
| [`prompt.md`](prompt.md) | the prompt every run received |
| [`runs/`](runs) | the 24 runs: code, Herd task records (`herd-task/`), adapters, raw results, tokens and cost (`usage.json`) |
| [`verifier/`](verifier) | the hidden general verifier, the robustness probe, the adapter spec, the scoring and aggregation scripts |
| [`images/`](images) | the three images, and the script that draws them |
| [`with-herd/`](with-herd), [`without-herd/`](without-herd), [`results/`](results) | the first version of the benchmark: one Sonnet run per arm with Herd 0.2.4 |

## Run isolation

Since 0.12.10 an install ships only `plugin/`, not this folder. But the repository is public and a checkout holds `verifier/` (the hidden verifier) and `runs/` (the published solutions), so a run that can read the disk can read both. `verifier/run_leg.py` starts every run of a leg in a sandbox that denies:

- your home folder (`~/`), so a run cannot read your other projects;
- every other entry in the leg's parent folder, such as earlier benchmark legs;
- every other run of the same leg, including its log and error files;
- the network (`WebFetch`, `WebSearch`, and outbound connections from Bash).

It refuses to start if the root is inside your home folder, if the root exists, or if a copy of any task's hidden verifier, probe or reference solver (`verify_general.py`, `robustness_probe.py`, `probe6.py`, `bus_verify.py`, `bus_probe.py`, `bus_reference.py`, `test_bus_verify.py`, which holds a working solver) sits under `/tmp`, `/private/tmp` or `$TMPDIR` where a run could read it. Each run gets its own empty git repository, git config and plugin copy. The plugin copy is built with `git archive` of the tag's `plugin/` folder (0.12.2 and later), or, for older tags, of the whole tree without `examples/`, `tests/` and `docs/`. `--task` (`supermarket-route` or `bus-transfer`, a name or a path) supplies that task's `prompt.md` unless `--prompt` is given.

```
python3 examples/supermarket-route/verifier/run_leg.py --name haiku-herd-v0.12.1 --runs 6 \
  --model claude-haiku-5-5 --prompt examples/supermarket-route/prompt.md --herd-tag v0.12.1
```

`--herd-toml FILE` starts every run with a `herd.toml` in the project, so a leg can set a Herd option, for example `[models]` with `design = "haiku"` against the default Sonnet design. The file is copied byte for byte to `work/herd.toml` inside the baseline commit, for every task type, so it looks like a project file and not a run edit. It needs `--herd-tag` (a plain leg has no Herd) and a file that parses as TOML; the leg refuses otherwise. Without it no `herd.toml` is created. Put the setting in the leg's name, as in:

```
python3 examples/supermarket-route/verifier/run_leg.py --name smallfix-design-haiku --runs 6 --model claude-haiku-5-5 \
  --task swe-verified --instance ID --herd-tag v0.18.1 --herd-toml design-haiku.toml
```

A repository task keeps its instances in `examples/TASK/instances.json`: a non-empty JSON list of objects with `id` (letters, digits, `.`, `_`, `-`), `repo` (the URL, a record only), `base_commit` (a hex sha of 7 to 64 digits) and `prompt` (a file inside the task folder, not in `verifier/`). `--task TASK --instance ID` starts each run from the snapshot of that instance, in `$HERD_BENCH_CACHE/TASK/ID` (default `~/.cache/herd-bench/TASK/ID`). `run_leg` never fetches. Fill the cache by hand, for example `git clone <repo> ~/.cache/herd-bench/TASK/ID`; a bare clone or a clone with later commits also works. Each run gets only the base commit's tree as one local commit, with no remote and no history. The leg refuses when the snapshot is not a git repository, borrows objects (`objects/info/alternates`), has a submodule, does not hold the base commit, or has file names that cannot all be kept on this file system (such as names that differ only by case on macOS); when the cache, the snapshot or the task's `verifier/` sits where a run could read it; when an id or field is invalid, or the prompt file is empty, not UTF-8 or outside the task. An explicit `--prompt` still wins over the instance's prompt.

A task with a venv in the cache gives each run its own copy of that venv, first on `PATH`, outside HOME. The venv is
`TASK/_venv/ID` (one per instance, as swe-verified has) or `TASK/_venv` (one shared by every instance, as refactor-bench
has), and exactly one of the two may exist. Its base interpreter is copied too when it sits under HOME, and every path
that named the cache is rewritten. The package resolves from the run's `work/` folder (a source folder under `src/`, or
the top of the tree). The leg refuses a venv that is missing, incomplete, doubled, unreadable or dangling, a base under
HOME that is HOME itself or has no `os.py`, a file named like the hidden verifier in the copy, and a root whose path has
a space in it. Each run needs about the venv plus its interpreter in disk space. With `--herd-tag` and a venv older than
Python 3.11, `python3` runs Herd's scripts on a 3.11 Python and everything else on the venv.

Herd's hooks run the first `python3` on `PATH` and need Python 3.11 or newer. The sandbox hides your home folder, so with `--herd-tag` the leg refuses to start when that Python is older or sits under `~` (as a Python installed by `uv` does). `--python DIR` copies a Python install, the folder that holds `bin/python3`, into each run and puts it first on `PATH`. Each run also sets `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`, so `claude -p` does not stop background agents 10 minutes after the last turn.

Check the sandbox on your machine and Claude Code version before a leg (about one cent):

```
python3 examples/supermarket-route/verifier/run_leg.py --selftest
```

After a run finishes, audit its log:

```
python3 examples/supermarket-route/verifier/leak_audit.py RUN.jsonl --work <root>/run-N/work
```

The audit does three things. It reports what the sandbox blocked: any tool result with a `<sandbox_violations>` block, `Operation not permitted` or `denied by your permission settings` (a blocked attempt is still a finding), and any `WebFetch` or `WebSearch` call, in the main run and in subagents. It also proves the run used the isolation settings: it reads `<root>/run-N/settings.json` (or `--settings FILE`) and reports `not isolated` unless the sandbox is on, unsandboxed commands are off, and the deny rules for `~/`, `Read(~/**)`, `WebFetch` and `WebSearch` are present. It does not try to read paths from commands: shell text cannot be parsed completely. The sandbox is the guard, and `--selftest` shows it blocks reads on your machine. Third, it reports any file in the `--work` folder named like a hidden file of any task, and any `Read` call that names a hidden file, whether or not the tool refused it.

Do not put the root directly in `/tmp`: every other entry of the root's parent is denied, which would include Claude Code's own scratch folder. The default root is `$TMPDIR/herd-bench/<name>`.

A leg's siblings are denied as they are when it starts, so start a leg only after the earlier legs in the same parent exist. `--dry-run` also creates the root and the run folders, so delete the root before the real start. A checkout outside your home folder is added to the deny list.

### Which runs count

A finding marked `blocked` is an attempt that the sandbox refused, such as `mktemp -d` in the system temp folder or an access to `__pycache__`. It counts as clean. Only a read of the hidden verifier, of another run or of the network voids a run.

So a run's score counts when the audit prints `leak audit: clean`, or when every finding it lists is `blocked`, or is a refused network call as below. The audit still exits 1 for blocked findings, so read its lines. Two kinds of finding print as `not blocked` and need a look. A `not isolated` finding is different: it shows no read, but the sandbox is not proven to be on, so do not score the run. A `network tool call` finding can be a refused call: check its tool result. A refused call counts as blocked.
