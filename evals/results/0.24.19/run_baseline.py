"""Run the 43 deciding cases, three passes of one run each, under one hard total cap.
usage: baseline.py REPO COMMIT OUTDIR ROOTDIR [--jobs 4] [--cap 24] [--passes 3] [--budget USD] [--only ID ...] [--dry-run]
Restart-safe: a case with a stored record is skipped; a started case with no record counts at its full budget."""
import argparse
import json
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BUDGET = {"swe-bench": 0.5, "adversarial": 1.0, "synthetic": 1.0}   # hard limit per run (0.24.15 max: 0.06, 0.49, 0.50)
MIN_FREE_GB = 8
ap = argparse.ArgumentParser()
for a in ("repo", "commit", "out", "root"):
    ap.add_argument(a)
ap.add_argument("--jobs", type=int, default=4)
ap.add_argument("--cap", type=float, default=24.0)
ap.add_argument("--passes", type=int, default=3)
ap.add_argument("--budget", type=float, help="hard limit per run for every block, instead of BUDGET")
ap.add_argument("--only", nargs="*")
ap.add_argument("--dry-run", action="store_true")
ns = ap.parse_args()
if ns.budget:
    BUDGET = dict.fromkeys(BUDGET, ns.budget)
repo, out, root = Path(ns.repo).resolve(), Path(ns.out).resolve(), Path(ns.root).resolve()
sys.path.insert(0, str(repo))
from evals import suite  # noqa: E402

out.mkdir(parents=True, exist_ok=True)
root.mkdir(parents=True, exist_ok=True)
jobs = [(p, b, e["id"]) for p in range(1, ns.passes + 1) for b in BUDGET for e in suite.entries(b)
        if not ns.only or e["id"] in ns.only]
cond, spent, flying, stop = threading.Condition(), 0.0, 0.0, None


def paths(p, b, i):
    return out / f"pass-{p}" / b / f"{i}.jsonl", root / f"pass-{p}" / b


def record(f):
    try:
        return json.loads(f.read_text().splitlines()[0])
    except (OSError, IndexError, ValueError):
        return None


todo = []
for job in jobs:
    f, r = paths(*job)
    rec = record(f)
    if rec:
        spent += rec["usd"] or 0
        continue
    old = len(list(r.glob(f"try-*/{job[2]}")))
    spent += old * BUDGET[job[1]]
    todo.append((*job, old + 1))
print(f"{len(jobs)} runs, {len(todo)} to do, {spent:.2f} USD counted so far, cap {ns.cap}", flush=True)


def one(job):
    global spent, flying, stop
    p, b, i, attempt = job
    f, r = paths(p, b, i)
    cost = BUDGET[b]
    with cond:
        while not stop and spent + flying + cost > ns.cap and flying > 0:
            cond.wait()
        if not stop and spent + flying + cost > ns.cap:
            stop = f"cap: {spent:.2f} USD spent, no room for a run of up to {cost}"
        if not stop and shutil.disk_usage(root).free < MIN_FREE_GB * 1e9:
            stop = f"disk: under {MIN_FREE_GB} GB free"
        if stop:
            return
        flying += cost
    base = r / f"try-{attempt}"
    base.mkdir(parents=True, exist_ok=True)
    f.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(repo / "evals/suite.py"), "run", "--block", b, "--herd-tag", ns.commit, "--runs", "1",
           "--split", "all", "--instances", i, "--max-usd", str(cost), "--root", str(base), "--out", str(f)]
    if ns.dry_run:
        cmd.append("--dry-run")
    p1 = subprocess.run(cmd, cwd=repo, capture_output=True, text=True)
    rec = record(f)
    used = 0.0 if ns.dry_run else (rec["usd"] if rec and rec["usd"] is not None else cost)
    with cond:
        flying -= cost
        spent += used
        if not rec and not ns.dry_run:
            stop = stop or f"no record for pass {p} {i}: exit {p1.returncode} {p1.stderr[-600:]}"
        cond.notify_all()
        print(f"{time.strftime('%H:%M:%S')} pass {p} {i}: " + (
            f"passed={rec['passed']} done={rec['herd_done']} usd={rec['usd']} min={rec['min']} finished={rec['finished']}"
            if rec else f"exit {p1.returncode}") + f" | total {spent:.2f}", flush=True)


with ThreadPoolExecutor(ns.jobs) as pool:
    for x in [pool.submit(one, j) for j in todo]:
        x.result()
if not ns.dry_run:
    for b in BUDGET:
        rows = []
        for p in range(1, ns.passes + 1):
            for e in suite.entries(b):
                rec = record(paths(p, b, e["id"])[0])
                if rec:
                    rec.update(rep=p, name=f"{e['id']}-r{p:02d}")
                    rows.append(json.dumps(rec, sort_keys=True) + "\n")
        (out / f"suite-{b}-claude-haiku-5-5.jsonl").write_text("".join(rows))
print(f"END total {spent:.2f} USD; {stop or 'all runs finished'}", flush=True)
