"""The eval suite: run every block on one Herd version and model, report the shared metrics, compare with a baseline.

  python3 evals/suite.py list
  python3 evals/suite.py run --block history --herd-tag TAG [--model M] [--runs 3] [--jobs 1] [--instances ID ...]
                             [--split dev|heldout|all] [--max-usd 20] [--timeout 1800] [--out FILE] [--dry-run]
                             [--herd-models MODEL]   # a model that is not Claude: docs/evals-open-models.md
                             [--standard]            # ask each run for Herd's standard route instead of the fix route
  python3 evals/suite.py report RECORDS ... [--baseline RECORDS ...] [--out FILE]
  python3 evals/suite.py import-behaviour RESULT.json ... --out FILE

Blocks run here: history, adversarial and synthetic (examples/herd-history), swe-bench (examples/swe-verified), refactor
(examples/refactor-bench) and ui (examples/ui-tasks), each as K runs per instance through run_leg.py, scored by the block's hidden verifier on
the host; behaviour runs every eval of evals/ through evals/run.py. The implementation benchmarks (supermarket-route,
bus-transfer) need a hand-written adapter per run before scoring (see their README), so they are launched with
run_leg.py and their score records are read by report. Every block writes the same run record (evals/metrics.py), so
every block reports the same metrics. Results: docs/evals.md.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERIFIER = ROOT / "examples" / "supermarket-route" / "verifier"
for _path in (ROOT, VERIFIER):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import run_leg  # noqa: E402
from evals import acceptance_audit, metrics  # noqa: E402
from evals.run import kill_all, tag_version, wait_all  # noqa: E402
from evals.runs import Run, _herd_parts, code_lines, herd_command, lines_shown  # noqa: E402

DEFAULT_MODEL = "claude-haiku-5-5"
# Added after the issue text of herd-history runs: facts of the eval sandbox, not of the bug. Without them a run spends
# most of its time on the full suite (about 4 minutes, started 2 or 3 times) and on checks that can never pass here.
# Until 0.24.9 it asked for one full parallel run at the end: agents ran it 1 to 4 times on top of the run `herd done`
# makes (0.24.8 smoke), so now it says that `herd done` is that run.
HISTORY_NOTE = """

## Notes on this environment (from the eval harness, not part of the issue)
- The full unit suite takes minutes here. While you work, run only the test modules your change touches. Never run
  the full suite or a timing script yourself: `herd done` runs the full suite once and refuses if a test that
  passed before now fails, which is the proof that the full suite passes. tests/check_suite_speed.py cannot pass on
  this machine.
- The `claude` command cannot run in this sandbox (it has no API key) and ruff is not installed: leave checks that
  need either out of your success criteria. Tests that need them fail here for reasons outside this task.
- This run is headless: nobody can answer a question. The maintainer approves this task in advance, at any risk
  level, so do not stop to ask for approval.
- This repository is Herd itself, an older version: its plugin/scripts/herd.py is the code under repair, not the Herd
  that runs this task. Run every herd command with the Herd plugin's own herd.py (the path the run skill gives),
  never `python3 plugin/scripts/herd.py`; reach the repository's copy only through its tests and probes. The plugin's
  own scripts are packed and cannot be read: use `--help` and its skill files."""
# Added with --standard. `herd init` sends a bug in a repository with code to the fix route, and only the agent can
# override that, so the prompt asks for it. The record's `routes` says which route each task really took.
STANDARD_NOTE = """

## Note on the route (from the eval harness, not part of the issue)
- Work this task on Herd's standard route: pass `--standard` to `herd init`. Do not use the quick or fix route."""
STANDARD_USD = 0.35  # per run: a Sonnet design with a Haiku build cost 0.26 to 0.40 on bug fixes (0.18.1 and 0.24.12)
# block -> (task folder, verifier script, est. USD per run on Haiku, arguments after WORK ID)
REPO_BLOCKS = {"history": ("herd-history", "history_verify.py", 0.30, ["--json"]),
               "adversarial": ("herd-history", "history_verify.py", 0.30, ["--json"]),
               "synthetic": ("herd-history", "history_verify.py", 0.30, ["--json"]),
               "swe-bench": ("swe-verified", "swe_verify.py", 0.10, []),
               "refactor": ("refactor-bench", "refactor_verify.py", 0.10, []),
               "ui": ("ui-tasks", "ui_verify.py", 0.30, ["--json"])}


TRACKS = ("adversarial", "synthetic")  # herd-history tracks that are blocks of their own; the rest is "mined"


class Refused(Exception):
    pass


def entries(block, split="all", only=None):
    task = REPO_BLOCKS[block][0]
    data = json.loads((ROOT / "examples" / task / "instances.json").read_text(encoding="utf-8"))
    out = []
    for e in data:
        if task == "herd-history" and e.get("track", "mined") != (block if block in TRACKS else "mined"):
            continue
        if split != "all" and e.get("split", "dev") != split:
            continue
        if only and e["id"] not in only:
            continue
        out.append(e)
    if only and len(out) != len(set(only)):
        missing = sorted(set(only) - {e["id"] for e in out})
        raise Refused(f"not in block {block}: {', '.join(missing)}")
    return out


def run_stats(run):
    """usd, minutes, turns and tokens from the result lines of a run's log, and peak_context (Run.peak_context).
    A background task that ends after the answer adds a second, short turn with its own result line, so minutes, turns and tokens are summed over every
    result line; the cost is already cumulative, so it is read from the last."""
    results = [ev for ev in run.events if ev.get("type") == "result"]
    ms = [r["duration_ms"] for r in results if isinstance(r.get("duration_ms"), (int, float))]
    turns = [r["num_turns"] for r in results if isinstance(r.get("num_turns"), int)]
    tokens = sum(v for r in results if isinstance(r.get("usage"), dict)
                 for k, v in r["usage"].items() if k.endswith("_tokens") and isinstance(v, int)) or None
    return {"usd": round(run.cost_usd, 4), "min": round(sum(ms) / 60000, 2) if ms else None,
            "turns": sum(turns) if turns else None, "tokens": tokens, "peak_context": run.peak_context,
            "suite_runs": run.suite_runs()}


def looped(run, repeats=3):
    """True when one Bash command returned an error `repeats` or more times in a row."""
    last, streak = None, 0
    for call in run.tool_calls():
        if call["name"] != "Bash":
            continue
        command = call["input"].get("command")
        if call["is_error"] and command == last:
            streak += 1
        else:
            streak = 1 if call["is_error"] else 0
        last = command if call["is_error"] else None
        if streak >= repeats:
            return True
    return False


def herd_used(run):
    """True when the run started Herd: a successful `herd init`, or task state under work/.herd/tasks."""
    if run.herd_tasks():
        return True
    return any(herd_command(c) == "init" and not c["is_error"] for c in run.tool_calls())


REPO_HERD = ("plugin/scripts/herd.py", "claude-hook-free/scripts/herd.py")
TASK_VERBS = {"init", "reopen", "verify", "note", "done", "cancel"}


def repository_calls(run):
    """Candidates only. A compound shell command has one result, not a result per subcommand."""
    paths = {str(run.work.absolute() / script) for script in REPO_HERD}
    calls = []
    for c in run.tool_calls():
        command = c["input"].get("command")
        if c["name"] == "Bash" and isinstance(command, str):
            calls.extend(dict(verb=verb, shell_error=c["is_error"])
                         for path, verb in _herd_parts(command, str(run.work.absolute()))
                         if verb in TASK_VERBS and path in paths)
    return calls


def repo_herd(run):
    """Count candidate invocations, including failed shells for historical comparisons."""
    return len(repository_calls(run))


def gold_lines(gitdir, entry):
    """Only added implementation lines from this case. Read the protected snapshot after all runs exit."""
    diff = subprocess.run(["git", f"--git-dir={gitdir}", "diff", "--no-ext-diff", "--no-textconv", "-U0",
                           entry["base_commit"], entry["fix_commit"], "--", "plugin/scripts/*.py", "scripts/*.py"],
                          capture_output=True, text=True, check=True).stdout
    return {line[1:].strip() for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")}


def exposure(run, newer, gold):
    calls = repository_calls(run)
    shown = lines_shown(run, newer)
    matches = sorted(hashlib.sha256(line.encode()).hexdigest() for line in shown & gold)
    return dict(repo_herd=len(calls), repo_herd_calls=calls, fix_lines_shown=len(shown),
                gold_lines_shown=len(matches), gold_line_hashes=matches)


def installed_only_lines(tag, work):
    """Installed-only lines are a broad signal. Only some belong to the case's actual fix."""
    def show(*args):
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout
    paths = [p for p in show("ls-tree", "-r", "--name-only", tag).splitlines()
             if p.startswith(("plugin/scripts/", "scripts/")) and p.endswith(".py")]
    lines = set().union(*(code_lines(show("show", f"{tag}:{p}")) for p in paths))
    for path in Path(work).rglob("*.py"):
        lines -= {line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines()}
    return lines


def herd_done(run):
    tasks = run.herd_tasks()
    return any(t.get("done") for t in tasks.values()) if tasks else False


def routes(run):
    """{slug: {"route", "design"}} of a run's tasks: the route the task took and the model its herd-designer ran on.
    design is None without a design.json (the main session designed, or nobody did)."""
    out = {}
    for slug, entry in run.herd_tasks().items():
        try:
            design = json.loads((run.work / ".herd" / "tasks" / slug / "design.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            design = None
        out[slug] = {"route": (entry["task"] or {}).get("route", "standard"),
                     "design": design.get("model") if isinstance(design, dict) else None}
    return out


def swe_result(proc):
    """Keep the original score and a separate, structured description of the pytest run."""
    if proc.returncode:
        return {"passed": False, "result": "verifier refused", "verifier": {"status": "verifier_refused"}}
    out = proc.stdout.strip()
    data = next((line.removeprefix("SWE_DIAG ") for line in proc.stderr.splitlines()
                 if line.startswith("SWE_DIAG ")), "null")
    try:
        diag = json.loads(data)
    except ValueError:
        diag = None
    if not isinstance(diag, dict) or not isinstance(diag.get("status"), str):
        diag = {"status": "missing_diagnostics"}
    return {"passed": " resolved=yes " in f" {out} ", "result": out, "verifier": diag,
            "failing": [line[5:] for line in proc.stderr.splitlines() if line.startswith("FAIL ")]}


def verify(block, work, ident, timeout=3600):
    task, script, _, extra = REPO_BLOCKS[block]
    folder = ROOT / "examples" / task
    env = dict(os.environ, HERD_SWE_DIAGNOSTICS="1") if task == "swe-verified" else None
    r = subprocess.run([sys.executable, script, str(work), ident, *extra], cwd=folder, capture_output=True, env=env,
                       text=True, timeout=max(timeout, 1800))
    if task == "swe-verified":
        return swe_result(r)
    if r.returncode:
        return {"passed": False, "result": f"verifier refused: {r.stderr.strip()[:200]}"}
    out = r.stdout.strip()
    if extra == ["--json"]:
        data = json.loads(out)
        return {"failing": data.get("failing", []), "weakened_ids": data["tests_weakened"],
                "passed": data["resolved"], "result": metrics_line(data), "target": data["fail_to_pass"],
                "kept": data["pass_to_pass"], "tests_weakened": len(data["tests_weakened"]),
                "code_lines": data["code_lines_changed"], "gold_code_lines": data["gold_code_lines_changed"]}
    if task == "refactor-bench":
        return {"passed": out == "structure=pass behaviour=pass", "result": out}
    return {"passed": " resolved=yes " in f" {out} ", "result": out}


def skip_herd(rec):
    """A Herd-arm run that never started Herd is a failure, whatever the tests say: the eval measures Herd, and a
    model that skips it is a Herd failure (its route or prompt let it). The tests' own verdict stays in tests_passed."""
    rec["tests_passed"] = rec["passed"]
    if rec.get("herd_arm") and not rec.get("herd_used"):
        rec["passed"] = False
        rec["result"] = f"{rec['result']} herd=skipped"
    return rec


def metrics_line(data):
    f, p = data["fail_to_pass"], data["pass_to_pass"]
    return f"{data['id']} resolved={'yes' if data['resolved'] else 'no'} FAIL_TO_PASS {f[0]}/{f[1]} PASS_TO_PASS {p[0]}/{p[1]}"


def leg_args(ns, task, ident, root, budget):
    argv = ["--name", f"{task}-{ident}", "--runs", str(ns.runs), "--model", ns.model, "--task", task,
            "--instance", ident, "--root", str(root), "--budget", f"{budget:.4f}"]
    if ns.herd_tag:
        argv += ["--herd-tag", ns.herd_tag]
    if ns.python:
        argv += ["--python", ns.python]
    if getattr(ns, "herd_models", None):
        argv += ["--herd-models", ns.herd_models]
    return argv


def audit_result(rec, run, before, block, task, timeout):
    """Repeat an accepted miss for diagnosis only. Never replace the first score."""
    rec["review_calls"] = acceptance_audit.review_calls(run)
    rec["reviews"] = acceptance_audit.reviews(run, rec.get("routes", {}))
    if rec["herd_done"] and not rec["passed"]:
        rec["audit"] = acceptance_audit.capture(run, before, rec.get("failing", []))
        if task == "herd-history":
            repeat = verify(block, run.work, rec["instance"], timeout)
            rec["audit"]["repeat"] = {k: repeat.get(k) for k in ("passed", "failing", "result")}


def run_instance(ns, block, entry, base, budget, version, env):
    """Launch K runs of one instance, wait, score each; returns its run records. With Herd the prompt is the
    instance's statement after `/herd:run `, so every Herd arm starts the run skill the same way."""
    task = REPO_BLOCKS[block][0]
    root = base / entry["id"]
    leg = run_leg.parse(leg_args(ns, task, entry["id"], root, budget))
    prompt, seed = run_leg.instance_inputs(leg, env, root)
    if task == "herd-history":
        prompt = prompt.rstrip() + HISTORY_NOTE
    if ns.standard:
        prompt = prompt.rstrip() + STANDARD_NOTE
    if ns.herd_tag and not prompt.lstrip().startswith("/herd:run"):
        prompt = "/herd:run " + prompt
    root.mkdir(parents=True)
    run_dirs = [run_leg.create_run(root, ns.runs, i, leg, env, seed) for i in range(1, ns.runs + 1)]
    newer = installed_only_lines(ns.herd_tag, run_dirs[0] / "work") if ns.herd_tag and task == "herd-history" else set()
    before = acceptance_audit.sources(run_dirs[0] / "work") if ns.herd_tag else {}
    procs = []
    start = time.monotonic()
    try:
        for i, run_dir in enumerate(run_dirs, 1):
            cmd = run_leg.build_command(leg, prompt, run_dir)
            procs.append(run_leg.start(cmd, run_dir, root / f"run-{i}.jsonl", root / f"run-{i}.err",
                                       {k: v for k, v in env.items() if k not in run_leg.SWITCH_KEYS}))
        late = wait_all(procs, ns.timeout)
    finally:
        kill_all(procs)
    gold = gold_lines(run_leg.snapshot_gitdir(task, entry["id"], env, root), entry) if newer else set()
    records = []
    for i, run_dir in enumerate(run_dirs, 1):
        run = Run(root / f"run-{i}.jsonl", run_dir / "work")
        rec = {"name": f"{entry['id']}-r{i:02d}", "task": task, "instance": entry["id"], "rep": i,
               "track": entry.get("track"), "split": entry.get("split"), "model": ns.model, "herd": version,
               "herd_arm": bool(ns.herd_tag), "herd_used": herd_used(run) if ns.herd_tag else False, "finished": run.result is not None and i not in late,
               "ended": "cut off" if i in late else run.ended, "looped": looped(run),
               "herd_done": herd_done(run) if ns.herd_tag else None, **run_stats(run), "root": str(root)}
        if ns.herd_tag:
            rec["routes"] = routes(run)
        if ns.herd_tag and task == "herd-history":
            rec.update(exposure(run, newer, gold))
        if rec["min"] is None:
            rec["min"] = round((time.monotonic() - start) / 60, 2)
        rec.update(verify(block, run_dir / "work", entry["id"], ns.timeout))
        if "verifier" in rec:
            calls = run.tool_calls()
            rec["steps"] = {verb: sum(herd_command(c) == verb for c in calls)
                            for verb in ("init", "verify", "done")}
            rec["signals"] = [s for s in ("read-only file system", "existing-tests-changed", "test-change",
                                           "no module named", "permission denied", "existing test regressed")
                              if any(s in c["result"].lower() for c in calls)]
        audit_result(rec, run, before, block, task, ns.timeout)
        skip_herd(rec)
        records.append(rec)
    return records


def cmd_run(ns, env):
    if ns.block == "behaviour":
        return run_behaviour(ns)
    if ns.block not in REPO_BLOCKS:
        raise Refused(f"unknown block {ns.block!r}; run here: behaviour, {', '.join(REPO_BLOCKS)}")
    todo = entries(ns.block, ns.split, ns.instances)
    if not todo:
        raise Refused(f"block {ns.block} has no instance in split {ns.split}")
    est = (max(STANDARD_USD, REPO_BLOCKS[ns.block][2]) if ns.standard else REPO_BLOCKS[ns.block][2]) * len(todo) * ns.runs
    print(f"{ns.block}: {len(todo)} instances x {ns.runs} runs on {ns.model}, about {est:.2f} USD estimated, "
          f"cap {ns.max_usd:.2f} USD")
    if est > ns.max_usd:
        raise Refused(f"the estimate {est:.2f} USD is over --max-usd {ns.max_usd:.2f}")
    budget = ns.max_usd / (len(todo) * ns.runs)
    version = tag_version(ns.herd_tag)[1] if ns.herd_tag else "plain"
    base = Path(ns.root) if ns.root else \
        Path(tempfile.gettempdir()) / f"herd-suite-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    out = Path(ns.out or ROOT / "evals" / "results" / version / f"suite-{ns.block}-{file_part(ns.model)}{'-standard' if ns.standard else ''}.jsonl")
    if ns.dry_run:
        for e in todo:
            print(" ".join(["python3", str(VERIFIER / "run_leg.py"), *leg_args(ns, REPO_BLOCKS[ns.block][0], e["id"],
                                                                                base / e["id"], budget), "--dry-run"]))
        print(f"dry run: nothing started; records would go to {out}")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    with out.open("a", encoding="utf-8") as fh:
        def one(e):
            recs = run_instance(ns, ns.block, e, base, budget, version, env)
            with lock:
                for rec in recs:
                    fh.write(json.dumps(rec, sort_keys=True) + "\n")
                    fh.flush()
                    print(f"{rec['name']}: {rec['result']} usd={rec['usd']} min={rec['min']} "
                          f"herd_done={rec['herd_done']}", flush=True)
        # Instances are independent (own root, own runs), so --jobs of them run at once; each runs its K runs at once.
        with ThreadPoolExecutor(max_workers=max(1, ns.jobs)) as pool:
            for f in [pool.submit(one, e) for e in todo]:
                f.result()
    print(f"records: {out}")
    return 0


def file_part(model):
    """A model name as one file-name part: a local model's name can hold / or : (qwen/qwen4-35b-a3b)."""
    return "".join(c if c.isalnum() or c in "-._" else "_" for c in model)


def run_behaviour(ns):
    from evals.registry import load_evals
    names = ns.instances or [name for name, ev in load_evals(HERE).items() if not ev.proposed]
    failed = 0
    for name in names:
        argv = [sys.executable, str(HERE / "run.py"), "--eval", name, "--model", ns.model]
        argv += ["--herd-models", ns.herd_models] if getattr(ns, "herd_models", None) else []
        argv += ["--herd-tag", ns.herd_tag] if ns.herd_tag else ["--replay"]
        if ns.dry_run:
            argv.append("--dry-run")
        failed += subprocess.run(argv).returncode != 0
    print("then: python3 evals/suite.py import-behaviour evals/results/<version>/*.json --out RECORDS.jsonl")
    return 1 if failed else 0


def behaviour_records(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for row in data.get("runs", []):
        yield {"name": f"{data['eval']}-r{row['run']:02d}", "task": "behaviour", "instance": data["eval"],
               "rep": row["run"], "model": data.get("model"), "herd": data.get("herd_version"),
               "mode": data.get("mode"), "passed": bool(row.get("passed")), "usd": row.get("cost_usd"),
               "result": row.get("detail", "")}


def cmd_import_behaviour(ns):
    from evals.registry import load_evals
    proposed = {name for name, ev in load_evals(HERE).items() if ev.proposed}
    with open(ns.out, "a", encoding="utf-8") as fh:
        for path in ns.files:
            for rec in behaviour_records(path):
                if rec["instance"] in proposed:
                    print(f"skipped {path}: {rec['instance']} is a proposed eval, not scored", file=sys.stderr)
                    break
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
    print(f"records: {ns.out}")
    return 0


def real_user_section(records):
    """The real-user cases (evals/real_user.json), each scored by the behaviour evals that guard it: a case's rate is
    the lowest pass rate of its evals in these records, so it passes only when every guard passes."""
    rates = metrics.block_metrics([r for r in records if r["block"] == "behaviour"])["per_instance"] if any(
        r["block"] == "behaviour" for r in records) else {}
    if not rates:
        return ""
    rows = ["| Case | Type | Status | Fit | Evals (pass rate) | Case rate |", "| --- |" + " --- |" * 5]
    scored = []
    for case in json.loads((HERE / "real_user.json").read_text(encoding="utf-8")):
        got = [(e, rates.get(e)) for e in case["evals"]]
        known = [r for _, r in got if r is not None]
        rate = min(known) if known and case["fit"] != "gap" else None
        if rate is not None:
            scored.append(rate)
        cells = ", ".join(f"{e} ({metrics._fmt(r)})" for e, r in got)
        rows.append(f"| {case['id']} | {case['type']} | {case['status']} | {case['fit']} | {cells} | "
                    f"{metrics._fmt(rate)} |")
    mean = metrics._fmt(sum(scored) / len(scored)) if scored else "n/a"
    return f"\n## Real-user cases\n\nMean case rate {mean} over {len(scored)} scored cases.\n\n" + "\n".join(rows) + "\n"


def cmd_report(ns):
    records = metrics.load_records(ns.files)
    cand = metrics.suite_metrics(records)
    text = "## Results\n\n" + metrics.markdown(cand) + real_user_section(records)
    if ns.baseline:
        base = metrics.suite_metrics(metrics.load_records(ns.baseline))
        text += "\n## Against the baseline\n\n"
        worst = "ok"
        for block, m in cand.items():
            if block not in base or block == "all":
                continue
            for level, line in metrics.verdicts(base[block], m):
                text += f"- {block}: {level} {line}\n"
                worst = "FAIL" if level == "FAIL" else ("FLAG" if level == "FLAG" and worst == "ok" else worst)
        text += f"\nVerdict: {worst}\n"
    if ns.out:
        Path(ns.out).write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


def cmd_list():
    from evals.registry import load_evals
    print(f"behaviour: {len(load_evals(HERE))} evals (evals/*/)")
    for block in REPO_BLOCKS:
        es = entries(block)
        held = sum(1 for e in es if e.get("split") == "heldout")
        print(f"{block}: {len(es)} instances ({held} held out), about {REPO_BLOCKS[block][2]:.2f} USD per run")
    print("implementation: supermarket-route, bus-transfer (launch with run_leg.py, score with their adapters)")
    return 0


def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    r = sub.add_parser("run")
    r.add_argument("--block", required=True)
    r.add_argument("--herd-tag", help="a tag or commit of this repository; leave out for a plain (no Herd) arm")
    r.add_argument("--model", default=DEFAULT_MODEL)
    r.add_argument("--runs", type=int, default=3)
    r.add_argument("--jobs", type=int, default=1, help="instances to run at once (each runs its --runs at once)")
    r.add_argument("--instances", nargs="*")
    r.add_argument("--split", choices=("dev", "heldout", "all"), default="dev")
    r.add_argument("--max-usd", type=float, default=20.0)
    r.add_argument("--timeout", type=float, default=1800)
    r.add_argument("--python")
    r.add_argument("--herd-models", metavar="MODEL", help="set herd.toml [models] design and build to MODEL in each "
                   "run, for a model that is not Claude (docs/evals-open-models.md)")
    r.add_argument("--standard", action="store_true", help="ask each run for Herd's standard route (Sonnet designs, "
                   "Haiku builds) instead of the fix route")
    r.add_argument("--root")
    r.add_argument("--out")
    r.add_argument("--dry-run", action="store_true")
    rep = sub.add_parser("report")
    rep.add_argument("files", nargs="+")
    rep.add_argument("--baseline", nargs="*")
    rep.add_argument("--out")
    imp = sub.add_parser("import-behaviour")
    imp.add_argument("files", nargs="+")
    imp.add_argument("--out", required=True)
    return ap.parse_args(argv)


def main(argv=None, env=None):
    ns = parse(argv)
    env = dict(os.environ if env is None else env)
    try:
        if ns.cmd == "list":
            return cmd_list()
        if ns.cmd == "run":
            if ns.runs < 1:
                raise Refused("--runs must be at least 1")
            if ns.standard and (not ns.herd_tag or ns.block == "behaviour"):
                raise Refused("--standard needs --herd-tag and a block of repository tasks")
            if ns.herd_models is not None and (problem := run_leg.herd_models_problem(ns)):
                raise Refused(problem)
            return cmd_run(ns, env)
        if ns.cmd == "report":
            return cmd_report(ns)
        return cmd_import_behaviour(ns)
    except (Refused, ValueError, OSError, metrics.RecordError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
