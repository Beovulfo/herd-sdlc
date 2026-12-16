# herd-sdlc

Herd is a Claude Code and Codex plugin: an evidence-based autopilot for building software. Humans give a goal
and success criteria, each with an executable check; agents deliver code and attach evidence; humans
review the evidence. Requirements: [`docs/PRD.md`](docs/PRD.md). Changes: [`CHANGELOG.md`](CHANGELOG.md).

## Layout
- `.claude-plugin/marketplace.json`: the marketplace, with the plugin's `source` set to `./plugin`. Everything an install ships is under `plugin/` (so `examples/` and `tests/` are never copied): `plugin/.claude-plugin/plugin.json`: the manifest. `plugin/hooks/hooks.json`: the pre-init hook (`herd preinit`, before `herd init` and `herd status`), the guard (`herd guard`, PreToolUse), the design hook (`herd design-hook`, SubagentStop) and the lint hook. `plugin/agents/herd-{designer,builder}.md`: the subagents for the `[models]` design and build settings. `plugin/skills/{run,criteria,evidence}/SKILL.md`: the skills; `plugin/skills/run/*.md` are reference files the run skill must read in full when their step applies; `herd done` enforces the adversarial one.
- Codex: `plugin/.codex-plugin/plugin.json` is the plugin manifest, and it points to `plugin/hooks/codex.json` (preinit, guard and lint only). `.agents/plugins/marketplace.json` is the Codex marketplace, with source `./plugin`. `plugin/skills/run/codex.md` is how the run skill works on Codex. `docs/codex.md` is the install guide.
- Hook-free editions: `plugin/skills/run/hook-free.md` is how the run skill works without hooks. `./scripts/package_hook_free.py` builds the two ZIPs (`python3 ./scripts/package_hook_free.py dist`). `claude-hook-free/` is the committed Claude Code folder; rebuild it with `python3 ./scripts/package_hook_free.py --folder claude-hook-free` after any `plugin/` change. `docs/hook-free.md` covers both editions and the public directories.
- `plugin/scripts/herd.py`: the CLI (init, check, detect, verify, status, done, cancel, reopen, pr, preinit, guard, design-brief, design-hook, lint, triage, rules, note). It uses `herd_detect.py` and `herd_triage.py`.
- `plugin/scripts/herd_arbiter.py`, `plugin/scripts/herd_escalation.py`: tested building blocks for the planned GitHub automation, not wired into the CLI yet.
- `tests/`: `test_*.py` files, by module or by feature.
- `evals/`: behaviour evals on a Herd version (issue #336): `run.py` (list, live, replay), `registry.py` (one folder per eval: `eval.py` and `fixture/`), `runs.py` (the stored-run readers scorers use). See `evals/README.md`. `suite.py` runs every block of the eval suite and reports the shared metrics of `metrics.py` against a baseline; `real_user.json` maps real-user failures to the evals that guard them. The design, metrics and thresholds: `docs/evals.md` (also the wiki's Evals page).
- `examples/herd-history/`: bug fixes mined from this repository's history (`mine.py`, `make_instance.py`, `inject.py` for adversarial regressions), scored by `history_verify.py`; `python3 history_verify.py --check` re-checks every instance at its fix and base commits.
- `examples/ui-tasks/`: three UI builds scored in headless Chromium by `ui_verify.py` (needs node and playwright to score).
- `docs/designs/`: specs, written with the Elephant-Goldfish Model (Herd dogfoods its own method). `docs/spikes/`: experiments. `docs/backlog.md`: deferred ideas. `docs/how-it-works.md`: the detail behind the README (run steps, models, settings, benchmark notes).
- `examples/supermarket-route/`: the benchmark, with and without Herd.
- `examples/swe-verified/`: five SWE-bench Verified bug fixes, scored on the host; run `cd examples/swe-verified && python3 -m unittest test_swe` (cache tests need `python3 prefetch.py` first; CI does not run them).
- `examples/bus-transfer/`: the second benchmark; when `examples/` changed, CI runs its verifier tests `test_bus_verify` and `test_bus_probe` from `examples/bus-transfer/verifier/` (with `BUS_FULL=1` for `test_bus_verify`).

## Checks
- Tests: `python3 -m unittest discover -s tests -t .` (CI always runs `lint` and Python 3.13; Python 3.11 and 3.12 only when code changed, the benchmark verifiers' tests in `examples/supermarket-route/verifier/` and `examples/bus-transfer/verifier/` only when `examples/` changed, and plugin validation only when plugin files changed; a push to main runs everything). CI runs the suite through `tests/check_test_seconds.py`, which fails when any test takes over 3 s; `python3 tests/check_suite_speed.py` must finish the suite under 50 s.
- Evals: `python3 -m unittest discover -s evals -t .`; the datasets: `cd examples/herd-history/verifier && python3 -m unittest test_history` and `cd examples/ui-tasks/verifier && python3 -m unittest test_ui`.
- Lint: `ruff check .` (ruff excludes `claude-hook-free`).
- Plugin: `claude plugin validate ./plugin` and, for the marketplace, `claude plugin validate .`. The hook-free folder: `claude plugin validate claude-hook-free`.
- Benchmark scoring: `cd examples/supermarket-route/verifier && python3 -m unittest test_run_leg test_leak_audit test_scoring`. `test_scoring` checks that `aggregate.py`, `probe_runs.py`, `robustness_probe.py` and `score_run.sh` still reproduce the numbers in `BENCHMARK.md`.

## Rules
- Python standard library only, Python 3.11 or newer. No new dependencies without a reason.
- GitHub (`gh`) is the only external service Herd talks to.
- Bump `version` in `plugin/.claude-plugin/plugin.json` and add a `CHANGELOG.md` entry whenever plugin files change: `claude plugin update` compares version numbers only, so installed copies stay stale otherwise.
- Keep the README, the skills and these docs in sync when behaviour changes.
- A success criterion without a runnable check is incomplete. "Done" means evidence exists (command output, commit SHA, timestamp), not that an agent says so. Run the check and show the output before claiming completion.
- Keep it minimal: no speculative abstractions.
- No credentials or private data in any file, commit or example. Use generic fixtures.

## Writing
- Plain, concise English. No emojis or em-dashes.
- Do not guess APIs, versions, flags, commit SHAs or package names: verify them in code or docs first.
