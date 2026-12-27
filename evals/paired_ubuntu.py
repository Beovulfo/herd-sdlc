"""One-off diagnostic on the 19 missed cases. Never use as a release baseline."""
import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path

versions = {"0.24.19": "f6fb2c2bcfce7979126529d3912004a7b755ead2", "0.24.20": "20fb74b34a00cd7719224ef0a5c828eff0ad72be"}
source = Path("evals/results/0.24.20/ubuntu-52095643248/suite-swe-bench-claude-haiku-5-5.jsonl")
cases = sorted({r["instance"] for r in map(json.loads, source.read_text().splitlines()) if not r["passed"]})
assert len(cases) == 19
jobs = [(i, p, v) for p in (1, 2, 3) for n, i in enumerate(cases)
        for v in (list(versions) if (p+n) % 2 else list(reversed(versions)))]
out = Path(sys.argv[1])
out.mkdir()
root = Path(tempfile.mkdtemp(dir="/tmp"))
cap = 5.7
limit = 0.5


def one(i, p, v):
    with tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True) as d:
        path = Path(d) / "record.jsonl"
        cmd = [sys.executable, "evals/suite.py", "run", "--block", "swe-bench", "--split", "all",
               "--herd-tag", versions[v], "--instances", i, "--runs", "1", "--max-usd", str(limit),
               "--model", "claude-haiku-5-5", "--root", d, "--out", str(path)]
        result = subprocess.run(cmd, capture_output=True)
        if result.returncode:
            raise RuntimeError(f"suite error {result.returncode} for {i} {v}")
        r = json.loads(path.read_text())
        assert r["instance"] == i and r["herd"] == v and "verifier" in r
        row = {k: r[k] for k in ("instance", "herd", "model", "ended", "finished", "herd_used", "herd_done",
                                 "passed", "tests_passed", "turns", "usd", "min", "steps", "signals", "verifier", "result")}
        row["rep"] = p
        (out / f"{i}-{v}-{p}.json").write_text(json.dumps(row, sort_keys=True))
        print(json.dumps(row), flush=True)
        if not r["finished"] or r["ended"] != "model" or not r["usd"]:
            raise RuntimeError("incomplete model run")
        return r["usd"] + 0.0001


spent = 0
pending = set()
with ThreadPoolExecutor(max_workers=4) as pool:
    while jobs or pending:
        while jobs and len(pending) < 4 and spent + (len(pending)+1)*limit <= cap:
            if shutil.disk_usage(root).free < 8e9:
                raise RuntimeError("low disk space")
            pending.add(pool.submit(one, *jobs.pop(0)))
        if not pending:
            raise RuntimeError("budget exhausted")
        done, pending = wait(pending, return_when=FIRST_COMPLETED)
        spent += sum(f.result() for f in done)
print(f"Completed 114 runs under {spent:.3f} USD")
