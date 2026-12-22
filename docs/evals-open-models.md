# Quick start: one eval case on a local open model

Experiment: run one behaviour eval with Herd on Qwen4 35B A3B in LM Studio, on your own machine. Claude Code stays
the inner harness (tools, hooks, plugin, sandbox); only the model behind it changes. Herd needs no code change for
that: it runs as hooks and a CLI inside Claude Code and never calls a model itself.

The case is `task_init`: does the `herd:run` skill run `herd init` and create a task? It is one run and the smallest
case in the suite, because a local model is slow. No API spend.

## 1. Requirements

- LM Studio with its `lms` command, and the model `qwen/qwen4-35b-a3b` (about 22 GB; plan for 32 GB of memory or
  more, since the context needs room too).
- Claude Code (`claude` on PATH). You do not need to be signed in: the model server answers instead of Anthropic.
- A `python3` of 3.11 or newer outside your home folder (Homebrew's is fine). The run's sandbox hides HOME and
  Herd's hooks need it.
- A clone of this repository.

## 2. Load the model with a large context

Claude Code's system prompt plus the Herd skill need well over LM Studio's default context, and Claude Code
compacts about 33k tokens below the context it is told. A one-line fix needs about 45k, so load 131072 (98304 at
least):

    lms get qwen/qwen4-35b-a3b
    lms load qwen/qwen4-35b-a3b --context-length 131072
    lms server start --port 1234

(Or in the app: download the model, load it with a 131072 context length, and start the server on port 1234.)

## 3. Run the case

From the repository root:

    python3 evals/open_model.py

That is all (add `--context 98304` when you loaded 96k: the script tells Claude Code the window, 131072 by default, or it
assumes a larger window and never compacts). With less than 83000 the script refuses every eval but `task_init`: the
run would compact in a loop and end on "Autocompact is thrashing". It checks that LM Studio lists the model, points Claude Code at it, and runs the eval. Expect several
minutes. Add `--dry-run` first to see the exact `claude` command without starting anything.

The last lines give the verdict and where the result is:

    run-1: pass  herd init ran without error; task hello has a task.toml with a goal
    task_init: 1/1 passed
    result: /tmp/herd-open-models/<herd version>/task_init.json

The run root (printed as `root: ...`) keeps `run-1.jsonl`, the full transcript, and `run-1/work/`, the repository
the model worked in. Rescoring it is free:

    python3 evals/run.py --eval task_init --replay <root> --results /tmp/herd-open-models

A failed run says how it ended: `(the model ended its turn)`, or `(the run ended on an error, not by the model: ...)`
when the server or the budget stopped it. Only the first can mean that the model skipped a step. An early end of turn
can still be the server's doing (a tool call it lost or cut): read the end of `run-1.jsonl` before you blame the model.

## What the script sets

`evals/open_model.py` is a thin wrapper. To do it by hand:

    export ANTHROPIC_BASE_URL=http://localhost:1234
    export ANTHROPIC_AUTH_TOKEN=lmstudio
    export ANTHROPIC_API_KEY=""
    export CLAUDE_CODE_ATTRIBUTION_HEADER=0            # lets LM Studio reuse its cache between turns
    export CLAUDE_CODE_MAX_CONTEXT_TOKENS=131072       # the context you loaded
    export CLAUDE_CODE_SUBAGENT_MODEL=qwen/qwen4-35b-a3b
    export ANTHROPIC_DEFAULT_HAIKU_MODEL=qwen/qwen4-35b-a3b   # and the same for SONNET, OPUS and FABLE
    python3 evals/run.py --eval task_init --herd-tag HEAD \
      --model qwen/qwen4-35b-a3b --herd-models qwen4-35b-a3b \
      --results /tmp/herd-open-models --timeout 1800

- `--herd-models qwen4-35b-a3b` writes `[models] design` and `build` into the run's `herd.toml`. Herd checks which
  model designed a task from the session log, and a setting matches any model id that contains it. Without this,
  Herd asks for a Sonnet design and a Haiku build (the fixtures pin Haiku), and `herd done` refuses a design made on
  another model. `task_init` stops before that step; the other evals do not.
- A second run of the same eval on the same Herd version is refused, to keep the first result: add `--overwrite` to
  replace it, or give another `--results` folder.
- `--results` keeps the result out of `evals/results/`, which holds the Claude baselines.
- Every eval run starts with `--strict-mcp-config`: no MCP servers, so the claude.ai connectors you may have signed
  in to add no tool definitions to a small context.

## Other models and servers

- llama.cpp's `llama-server`, for example the one Unsloth installs at `~/.unsloth/llama.cpp/llama-server`. Give the
  model a short name with `--alias` and pass the same name to the script:

      llama-server -m <model>.gguf --alias qwen4-35b-a3b -c 131072 --jinja --port 1234
      python3 evals/open_model.py --model qwen4-35b-a3b
- Another model: `python3 evals/open_model.py --model <name as LM Studio lists it>`.
- Ollama: `python3 evals/open_model.py --base-url http://localhost:11434 --model qwen4:35b-a3b-q4_K_M`, with the
  server started as `OLLAMA_CONTEXT_LENGTH=131072 ollama serve`.
- Another case: `--eval red_first` or `--eval finish`. They do much more work per run. `python3 evals/run.py --list`
  shows every eval.
- Every suite eval, one after another: `--eval all --runs 1`. Expect hours: a local server answers one run at a
  time, and each run may take up to the 30-minute `--timeout`.

## The bug track

The bug track (mined Herd bugs and adversarial cases, scored by hidden tests) runs the same way:

    python3 evals/open_model.py --ce smoke

It runs the CE smoke tier, 8 cases, one at a time (add `--timeout 3600` for a slow model: a case is cut at 30
minutes by default), and gates the result against the newest Claude records, so
expect the verdict to compare the two models. Each case can take up to the 30-minute limit: plan for hours.
`--dry-run` shows the plan. By hand: `evals/ce.py run` and `evals/suite.py run` take `--herd-models` (and
`ce.py run` takes `--model`, `--jobs` and `--usd-per-run`), and `run_leg.py --herd-models` does the work: it
rewrites `[models]` in the instance's own `herd.toml` and keeps its other tables. Keep the records out of
`evals/results/` (the script writes to `--results`): CE takes its baseline from the newest records there.

## A measured run

2026-12-21, Herd 0.24.12, Apple M1 Max with 32 GB: Unsloth's `Qwen4-35B-A3B` GGUF at UD-IQ2_M under `llama-server`
(64k context), `task_init` passed 1/1 in about 4 minutes: 12 turns, 10 tool calls, no tool errors. Reading Claude
Code's first prompt (about 26.5k tokens) took about 70 s at about 375 tokens/s; writing ran at 35 to 44 tokens/s. A
21 GB model that did not fit in GPU memory was far slower (about 2 tokens/s), too slow for the 30-minute limit: pick
a quantization that fits. The same setup at 128k context then passed `red_first` and `finish` (1 run each, about 5
minutes each, peak input about 45k tokens); in `finish`, `herd done` accepted the task.

## Known issues

Status on 2026-12-21: the setup works end to end, but no real bug (bug track) has been fixed on Qwen4 yet. The
work is on hold; [spike S9](spikes/s9-open-models.md) has every run.

- **Context window.** Claude Code does not know a local model's window and assumes one larger than the server's,
  so it never compacts and the run ends on an API error at the server's limit (it happened at 131,071 tokens).
  `open_model.py` tells it the window (`--context`, default 131072); it then compacts about 33k below it. A run starts at
  about 32k tokens (system prompt, tools, Herd skill), about a quarter of 131k. Compaction then works: in one run it
  compacted 4 times at about 99k, down to about 18k, and never hit the limit.
  At 64k it compacts at about 33k, a few thousand tokens after the start: on 2026-12-22 `red_first` and `finish` both
  ended on "Autocompact is thrashing" before `herd init`, so the script now refuses that size.
- **Speed.** A 3-bit Qwen4 on a 32 GB M1 Max takes far longer than Claude: one bug that Haiku fixes in about 9
  minutes was not fixed in 55 (it had reached failing tests, no fix). Most of the time is generation, mostly
  thinking, and each compaction takes 2 to 3 minutes. Give bug cases a cap well over 60 minutes (`--timeout`).
- **Memory.** At 131k context `llama-server` used about 23 GB and the Mac swapped. A larger context is possible
  (Qwen4's native window is 1M and only 11 of its 41 layers keep a per-token cache), but on 32 GB it needs a
  quantised key cache (`--cache-type-k q8_0`) and a smaller prompt cache (`--cache-ram 2048`); not tested yet.
- **Tools.** Every eval run starts without MCP servers (`--strict-mcp-config`), so the prompt holds 29 tools, not
  the 195 a claude.ai login can add.
- **Guard.** Escaped backticks inside a quoted `herd init --request` are read as a file write and refused
  (issue 475): avoid backticks in the request text.

## Limits

- The cost in the result is Claude Code's fallback estimate for a model it does not know, not a real cost.
- One run of one case says whether the plumbing works and gives a first look at the model's behaviour. It is not a
  comparison with Claude: that needs the bug track (above), and more than one run per case.
- What Herd needs for open models, and how this was checked without one: [spike S9](spikes/s9-open-models.md).

Sources: [LM Studio, Claude Code](https://lmstudio.ai/docs/integrations/claude-code),
[LM Studio, `lms load`](https://lmstudio.ai/docs/cli/load),
[Qwen4 35B A3B in LM Studio](https://lmstudio.ai/models/qwen4-35b-a3b),
[Ollama, Claude Code](https://docs.ollama.com/integrations/claude-code),
[Claude Code, model configuration](https://code.claude.com/docs/en/model-config).
