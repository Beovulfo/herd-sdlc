#!/usr/bin/env python3
"""Run one behaviour eval with Herd on a local open-weight model (experiment, docs/evals-open-models.md).

  python3 evals/open_model.py                      # task_init on qwen/qwen4-35b-a3b in LM Studio at localhost:1234
  python3 evals/open_model.py --model M --base-url URL --eval NAME [--runs N] [--dry-run]
  python3 evals/open_model.py --eval all --runs 1   # every suite eval (not PROPOSED), one after another
  python3 evals/open_model.py --ce smoke            # the bug track's CE smoke tier (8 cases), one case at a time

Claude Code stays the harness: only its model changes. The server must speak the Anthropic Messages API
(LM Studio, Ollama). This checks that the server lists the model, sets Claude Code's environment for it, and runs
evals/run.py with `--herd-models` so that Herd's [models] settings name the model too. Results go to a temporary
folder unless --results is given, never beside the Claude baselines in evals/results/.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from evals import registry, run  # noqa: E402

COMPACT_RESERVE = 33000  # Claude Code compacts this far below the window it is told (measured: docs/spikes/s9-open-models.md)
WORK_TOKENS = 50000  # what a run needs before it compacts: a one-line fix peaked at 44.6k on Qwen4
TIERS = ("HAIKU", "SONNET", "OPUS", "FABLE")


def parse(argv):
    ap = argparse.ArgumentParser(prog="evals/open_model.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", default="qwen/qwen4-35b-a3b", help="the model name the server lists")
    ap.add_argument("--base-url", default="http://localhost:1234", help="LM Studio: 1234, Ollama: 11434")
    ap.add_argument("--token", default="lmstudio", help="the server's API token, if it asks for one")
    ap.add_argument("--eval", dest="name", default="task_init", help="an eval name, or all (the suite's evals)")
    ap.add_argument("--runs", type=int, metavar="N", help="runs per eval (default: the eval's RUNS); a local server "
                    "answers one request at a time, so runs of one eval wait for each other")
    ap.add_argument("--herd-tag", default="HEAD")
    ap.add_argument("--results", default=os.path.join(tempfile.gettempdir(), "herd-open-models"))
    ap.add_argument("--timeout", default="1800", help="seconds per run; a local model is slow")
    ap.add_argument("--context", type=int, default=131072, metavar="TOKENS",
                    help="the context the server was loaded with; Claude Code compacts about 33000 tokens below it (default 131072)")
    ap.add_argument("--ce", metavar="TIER", help="run a bug-track tier of evals/ce.py (smoke or full) instead of --eval; "
                    "records go to --results, gated against the newest Claude records")
    ap.add_argument("--overwrite", action="store_true", help="replace an earlier result of the same eval and Herd version")
    ap.add_argument("--dry-run", action="store_true", help="check the server, print the command, start nothing")
    ns = ap.parse_args(argv)
    if ns.overwrite and ns.ce:
        ap.error("--overwrite is for --eval: a --ce run adds to the records in --results; give a new --results folder "
                 "for a fresh set")
    return ns


def herd_setting(model):
    """The [models] value for the model: its last path part, so it matches however the server names it in replies
    (`qwen/qwen4-35b-a3b` and `qwen4-35b-a3b` both contain `qwen4-35b-a3b`)."""
    return model.rstrip("/").rsplit("/", 1)[-1]


def listed_models(base_url, token, timeout=10):
    """The model ids the server lists at /v1/models. OSError or ValueError when it cannot be read."""
    req = urllib.request.Request(base_url.rstrip("/") + "/v1/models", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [m["id"] for m in data.get("data", []) if isinstance(m, dict) and isinstance(m.get("id"), str)]


def context_problem(context, name):
    """Why the context is too small for the eval, or None. task_init stops early, so it runs on less."""
    if name == "task_init" or context - COMPACT_RESERVE >= WORK_TOKENS:
        return None
    return (f"a {context} context is too small for {name}: Claude Code compacts {COMPACT_RESERVE} tokens below it, at about "
            f"{max(0, context - COMPACT_RESERVE)}, and even a one-line fix needs about 45000. The run would compact in a loop "
            "and end on 'Autocompact is thrashing'. Load the model with 98304 or more (131072 is better) and pass "
            "--context with that number")


def model_env(env, model, base_url, token, context=131072):
    """Claude Code's environment for the model: every request and every model tier goes to it. Claude Code does not
    know a local model's window (it assumes one larger than the server's), so it is told the server's, or it never
    compacts. It then compacts about 33000 tokens below that by itself; the settings that move compaction only make it
    earlier, so none is set."""
    out = {**env, "ANTHROPIC_BASE_URL": base_url.rstrip("/"), "ANTHROPIC_AUTH_TOKEN": token,
           "CLAUDE_CODE_MAX_CONTEXT_TOKENS": str(context),
           "ANTHROPIC_API_KEY": "", "CLAUDE_CODE_SUBAGENT_MODEL": model,
           "CLAUDE_CODE_ATTRIBUTION_HEADER": "0"}  # LM Studio: a header that changes per request defeats its cache
    out.update({f"ANTHROPIC_DEFAULT_{t}_MODEL": model for t in TIERS})
    return out


def main(argv=None, env=None):
    ns = parse(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ if env is None else env)
    if problem := context_problem(ns.context, "the bug track" if ns.ce else ns.name):
        print(f"refused: {problem}.", file=sys.stderr)
        return 2
    try:
        models = listed_models(ns.base_url, ns.token)
    except (OSError, ValueError) as e:
        print(f"refused: no model server at {ns.base_url} ({e}). Start it first: in LM Studio, "
              "`lms server start`; in Ollama, `ollama serve`.", file=sys.stderr)
        return 2
    if ns.model not in models:
        print(f"refused: {ns.base_url} does not list {ns.model}. It lists: {', '.join(models) or 'nothing'}. "
              "Load or download it, or pass --model with one of those names.", file=sys.stderr)
        return 2
    if ns.ce:
        return run_ce(ns, env)
    names = suite_evals() if ns.name == "all" else [ns.name]
    print(f"model: {ns.model} at {ns.base_url}; Herd [models] design and build = {herd_setting(ns.model)!r}", flush=True)
    codes = {}
    for name in names:
        argv = ["--eval", name, "--herd-tag", ns.herd_tag, "--model", ns.model, "--herd-models",
                herd_setting(ns.model), "--results", ns.results, "--timeout", ns.timeout,
                "--max-usd", "10"]  # the cost is a fallback estimate, not a charge
        argv += (["--runs", str(ns.runs)] if ns.runs else []) + (["--dry-run"] if ns.dry_run else [])
        argv += ["--overwrite"] if ns.overwrite else []
        if len(names) > 1:
            print(f"== {name}", flush=True)
        codes[name] = run.main(argv, env=model_env(env, ns.model, ns.base_url, ns.token, ns.context))
    if len(names) > 1:  # exit 0: ran (pass counts above), 2: refused
        print("summary: " + ", ".join(f"{n} exit {c}" for n, c in codes.items()), flush=True)
    return max(codes.values())


def run_ce(ns, env):
    """evals/ce.py on the model: one case at a time (a local server answers one request at a time) and a budget per
    run far above Claude Code's fallback cost estimate, which is not a charge."""
    argv = [sys.executable, str(HERE / "ce.py"), "run", "--tier", ns.ce, "--herd-tag", ns.herd_tag, "--model", ns.model,
            "--herd-models", herd_setting(ns.model), "--jobs", "1", "--usd-per-run", "50",
            "--timeout", ns.timeout, "--out-dir", os.path.join(ns.results, "ce-" + ns.ce)]
    print(f"model: {ns.model} at {ns.base_url}; bug-track tier {ns.ce}. The USD figures below are budgets for Claude "
          "Code's fallback estimate; a local model is not charged.", flush=True)
    return subprocess.run(argv + (["--dry-run"] if ns.dry_run else []),
                          env=model_env(env, ns.model, ns.base_url, ns.token, ns.context)).returncode


def suite_evals():
    """The evals a suite run counts: every eval folder except PROPOSED ones, in name order."""
    return [name for name, ev in registry.load_evals(HERE).items() if not ev.proposed]


if __name__ == "__main__":
    sys.exit(main())
