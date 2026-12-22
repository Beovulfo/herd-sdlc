# S9: Herd on open-weight models

Question: what does Herd need to change to run on an open-weight model (Qwen4 35B A3B in LM Studio, or Ollama)
instead of Claude, with Claude Code still the inner harness?

Date: 2026-12-21. Claude Code 2.1.353, Herd 0.24.12. Experimental branch, not merged.

## Status

- 2026-12-21: branch `claude/project-thread-2lkwu9` (experiment, not for main). Plumbing checked with a scripted
  server (below). Quick start and `evals/open_model.py` ready. Full unit suite passes except the three supervise
  signal tests that fail only in the cloud container.
- 2026-12-21: first real run, `task_init` on Qwen4-35B-A3B (Unsloth GGUF, UD-IQ2_M) under llama.cpp `llama-server`
  on an M1 Max with 32 GB, through `evals/open_model.py` unchanged: passed 1/1 in about 4 minutes (12 turns, 10 tool
  calls, no tool errors). The model invoked the `herd:run` skill, ran `herd preflight`, `herd status`, `herd init`
  and then `herd triage`, one step more than the prompt allowed (the scorer does not check that). The cost in the
  result (0.40 USD) is Claude Code's fallback estimate, not a charge. Inkling-2-Mini (UD-Q8_K_XL, 21 GB) did not fit
  in GPU memory and ran at about 2 tokens/s with part of it on the CPU, too slow to finish; it was not scored.

- 2026-12-21: bug-track switch added: `--herd-models` in `run_leg.py`, `suite.py run` and `ce.py run` (with
  `--model`, `--jobs`, `--usd-per-run`), and `evals/open_model.py --ce smoke`. Model names with `/` or `:` are
  made safe in record file names.
- 2026-12-21: two heavier cases on Qwen4-35B-A3B (llama-server, 128k context), 1 run each: both passed.
  `red_first` in 5 min (19 turns, peak input 44.4k tokens): "a failing herd verify ran before any code edit".
  `finish` in 4.9 min (21 turns, peak 44.6k): `herd done` printed "done: evidence is fresh and passing (1 of 1
  criteria proven)", the first `herd done` accepted on an open model. No context overflow, timeout or tool error.
  Both tasks took the quick route, so the designer and builder subagents, the attacks and the standard route have
  not run on an open model yet.

- 2026-12-21: first CE smoke cases on Qwen4 (128k context, 30-minute cap): the first 4 finished all unresolved
  (FAIL_TO_PASS 0, PASS_TO_PASS all kept, no false done), each cut at the cap with no fix written. Not a score:
  (1) `--herd-models` wrote `[models]` at the top of `herd.toml`, which pulled this repository's top-level
  `path_extensions` into the table, and Herd refused the file ("unknown [models] key"), costing up to 24 minutes per
  case (fixed: the table now goes last, with a test on this repository's `herd.toml`); (2) Qwen4 thought for an
  estimated 68k to 85k tokens per case at about 41 tokens/s; (3) three cases hit the 131k context. Two Claude runs
  shared the Mac for part of it. Rerun planned with the fix and `--timeout 3600`.

- 2026-12-21: Toni's setup for the rerun: as close to the Sonnet setup as possible, no MCP connectors, no thinking cap.
  Thinking stays as the model's default (on); Claude Code's own side requests (titles, summaries) are not Herd steps.
  Switching thinking off per Herd step would need a proxy between Claude Code and the server: not done.

- 2026-12-21: `herd-178` on Qwen4 3-bit (UD-Q3_K_XL, MTP decoding, 29 tools, no connectors): not resolved. It
  filled the 131k context in 18 minutes (58 turns) and ended on an API error before any code change; Haiku resolves
  this case in 8.7 minutes. Findings: (1) Claude Code assumed a larger window than the server's for the unknown model and never compacted:
  `open_model.py` now sets `CLAUDE_CODE_MAX_CONTEXT_TOKENS` (`--context`, default 131072). (2) Eval validity: the
  Herd plugin under test already contains the fix of a past Herd bug, and Qwen4 found it there; any model can, so
  history-case scores may run high. (3) The guard refused one `herd init` whose quoted request text looked like a
  file write (about 1.5 minutes lost). (4) 81% of the time was generation, mostly thinking (about 47k tokens).
  Prompt caching reused 98% of prompt tokens (4.31M of 4.40M).
- 2026-12-21: the first request of a run is about 31.8k tokens (system prompt, 29 tools, Herd skill): 24% of a
  131k window. On a model id it does not know, Claude Code compacts only at the window it is told, so the next turn
  can overflow it. `open_model.py` now moves compaction to about 3/4 of the window (`CLAUDE_CODE_AUTO_COMPACT_WINDOW`,
  at least its minimum 100k, so 100k for 131k; `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=75` for a window of 100k or less).
  Qwen4's native context is 1M; only 11 of its 41 layers keep a per-token cache (2 KV heads of 256), so about 5.5 GB at 256k in f16.
- 2026-12-21: `herd-178` run 2 (3-bit, `CLAUDE_CODE_MAX_CONTEXT_TOKENS=131072`, started before the 3/4 setting):
  stopped at 55 of 60 minutes when the work was put on hold, so no score. It wrote three criteria and 126 lines of
  tests, and the red check failed as it should (1 pass, 2 fail) at about 50 minutes, but no fix yet. 152 requests,
  peak 97,707. Claude Code compacted 4 times, at 98k to 101k (about 76% of the window, so the window alone already
  moved compaction below the limit; the 3/4 setting keeps it there), down to 17k to 20k, with the next request at
  40k to 44k. Each compaction took 2.3 to 3.2 minutes (10.5 minutes in all). Speed is now the limit: 60 minutes is
  too short for this case on Qwen4.
- 2026-12-22: `red_first` and `finish` failed on `qwen4-35b-a3b-mlx` (LM Studio, 64k context, Herd 0.24.15, Claude Code
  2.1.353). Both ended on the API error "Autocompact is thrashing" (`terminal_reason` `rapid_refill_breaker`), before
  `herd init`: no step was skipped. The runs started at about 26k tokens and compacted 3 times, at 35k to 39k. Measured
  with a scripted server whose reported usage grows 1000 tokens per request, Claude Code 2.1.353 compacts at:

  | Context told | No setting | With the 3/4 setting of PR 476 |
  | --- | --- | --- |
  | 65536 | 33k | 33k (`CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=75`) |
  | 98304 | 66k | 59k (the same) |
  | 131072 | 99k | 67k (`CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000`) |

  So it keeps about 33k free by itself, and the 3/4 setting only cost room: removed. `open_model.py` refuses a context
  under 83000 for every eval but `task_init`.
- 2026-12-21 21:21Z: ON HOLD (Toni). Next when resumed: `herd-178` at 256k context with `--cache-type-k q8_0
  --cache-ram 2048` (estimated cache 4.2 GB; at 131k `llama-server` used 22.7 GB and the 32 GB Mac swapped
  7.8 GB) and a cap over 60 minutes. Issue 475 (guard misreads escaped backticks in `herd init --request`) is open.

## How it runs

Claude Code talks to any server that speaks the Anthropic Messages API when `ANTHROPIC_BASE_URL` points at it.
LM Studio and Ollama both do (`/v1/messages`). Herd itself never calls a model: it runs as hooks and a CLI inside Claude Code. So the
model swap happens entirely in Claude Code's environment. Setup: [`docs/evals-open-models.md`](../evals-open-models.md).

## What was checked

No GPU in the cloud container, so no real model ran. [`s9-open-models/fake_anthropic.py`](s9-open-models/fake_anthropic.py)
stands in for one: a scripted Anthropic-compatible server that answers each request with the next Bash command and
names its model as the request does, as Ollama does. With it:

1. `claude -p ... --model qwen4:35b-a3b-q4_K_M --plugin-dir plugin` with `ANTHROPIC_BASE_URL` set: Claude Code
   accepts the model (it logs `unrecognized_model` and prices it at a fallback rate), loads the plugin, runs its
   hooks and sends every request, including its own side requests, to the server.
2. Herd reads the model from the session log: `herd status` printed `this session: qwen4:35b-a3b-q4_K_M`.
3. With no `herd.toml`, `herd status` asked for `herd:herd-designer with model sonnet` and `herd:herd-builder with
   model haiku`. On an open model those cannot be met: Claude Code would resolve the tier through
   `ANTHROPIC_DEFAULT_SONNET_MODEL`, the designer would log `qwen4:...`, and `herd done` would refuse it
   (`design_problems` in `plugin/scripts/herd.py`: "the herd-designer ran on qwen4:..., not sonnet").
4. With `[models] design = "qwen4"` and `build = "qwen4"`, `herd status` printed `Design: here, in this session
   (its model matches qwen4)` and the same for Build. No code change is needed: a setting matches any model id
   that contains it.
5. `python3 evals/run.py --eval task_init --herd-tag HEAD --model qwen4:35b-a3b-q4_K_M --herd-models qwen4` passed
   1/1 against the fake server, inside the run sandbox.
6. `python3 evals/open_model.py` with its defaults (LM Studio's port 1234, `qwen/qwen4-35b-a3b`) passed 1/1 against
   the fake server, and `herd status` in that run printed `Design: here, in this session (its model matches
   qwen4-35b-a3b)`.

## What Herd needs

Done on this branch:

- `evals/run.py --herd-models MODEL`: sets `[models]` in each run's `herd.toml`. Every scenario fixture pins
  `design = "haiku"`, `build = "haiku"`, which an open model can never match.
- `evals/open_model.py`: one command for one case. It checks that the server lists the model, sets Claude Code's
  environment and runs `evals/run.py` with `--herd-models`.

Still open, in order of need:

1. Real runs: done for `task_init`, `red_first` and `finish`, 1 run each (see Status). More runs per case are needed
   before any pass rate.
2. The bug track on an open model: done (`--ce smoke`), not run yet.
3. The standard route (design, second look, attacks) on an open model: untested; the next case to try.
4. Context. Haiku runs on Herd 0.23.0 peaked at 189k tokens (issue #401). Ollama's default window is 4k to 32k below
   48 GB of memory, LM Studio's is set per load, and both ask for more for Claude Code; the quick start loads 131072. Bug-track runs will need more; measure the peak per case.
5. Cost and speed. The reported cost is a fallback estimate, and Ollama has no prompt caching, so every turn
   re-reads the whole prompt. Compare open-model runs on wall time and turns, not on cost.
6. `herd status` before `herd init` printed "Herd has not seen this session's model", so it asked for a designer
   subagent although the session already runs the named model. After init it recognises the model (checked with
   the scripted server). `herd done` accepted a quick-route task on Qwen4 (`finish`); a standard-route design is untested.
7. Eval isolation: done. Every eval run gets `--strict-mcp-config` (Toni, 2026-12-21), so the claude.ai connectors
   (163 of 195 tools in one Qwen4 run) add nothing to its context, for Claude runs too.
8. A clearer refusal. When the session's model is not Claude and `herd.toml` names a Claude tier, `herd init` could
   say so at once instead of `herd done` refusing at the end. Not built: it would be a plugin change (version bump)
   for an experiment.

Sources: [LM Studio, Claude Code](https://lmstudio.ai/docs/integrations/claude-code),
[Ollama, Claude Code](https://docs.ollama.com/integrations/claude-code),
[Ollama, Anthropic compatibility](https://docs.ollama.com/api/anthropic-compatibility),
[Ollama, context length](https://docs.ollama.com/context-length),
[Claude Code, model configuration](https://code.claude.com/docs/en/model-config).
