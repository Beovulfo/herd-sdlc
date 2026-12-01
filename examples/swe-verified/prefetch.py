#!/usr/bin/env python3
"""Fill the local cache that swe_verify.py and run_leg.py read for the swe-verified benchmark.

  python3 prefetch.py [ID ...]        (no ID: every instance in instances.json)

The cache is $HERD_BENCH_CACHE, or ~/.cache/herd-bench, plus swe-verified/. For each instance it holds:
  ID/                  a git snapshot of the repository at the base commit (what run_leg.py reads)
  _data/ID/            swe_row.json, swe_test.patch, swe_gold.patch and, written last, the ready marker
  _venv/ID/            a venv with the pinned requirements, built by uv
The only network call is one dataset row from the Hugging Face datasets-server. Patches go to the cache only,
never into the repository. A ready instance is skipped unless its instances.json entry changed. Needs git and uv on PATH.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSTANCES = HERE / "instances.json"
NAME = "swe-verified"
READY = "ready"
DATASET = "princeton-nlp/SWE-bench_Verified"
ROWS_URL = "https://datasets-server.huggingface.co/filter"
FIELDS = ("id", "repo", "base_commit", "prompt", "python", "source", "package", "requirements")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def one_line(err):
    return " ".join(str(err).split())


def cache_root(env=None):
    """The swe-verified folder of the cache: $HERD_BENCH_CACHE or ~/.cache/herd-bench, then swe-verified."""
    env = os.environ if env is None else env
    base = env.get("HERD_BENCH_CACHE") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".cache", "herd-bench")
    return Path(base) / NAME


def check_entry(entry, where):
    """Raises ValueError unless entry has every field of instances.json with a usable value."""
    if not isinstance(entry, dict):
        raise ValueError(f"{where} is not an object")
    for field in FIELDS:
        value = entry.get(field)
        if field == "requirements":
            good = isinstance(value, list) and bool(value) and all(isinstance(r, str) and "==" in r for r in value)
        else:
            good = isinstance(value, str) and bool(value)
        if not good:
            raise ValueError(f"{where} needs {field} (a non-empty string; requirements: name==version strings)")
    if not ID_RE.match(entry["id"]):
        raise ValueError(f"{where} has an id that is not a plain name: {entry['id']!r}")
    if not SHA_RE.match(entry["base_commit"]):
        raise ValueError(f"{where} needs base_commit as a full lowercase sha")


def load_instances():
    """The entries of instances.json by id, in file order. Raises ValueError for a file that cannot be used."""
    path = Path(INSTANCES)
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"{path} is not readable UTF-8 JSON") from None
    if not isinstance(data, list) or not data:
        raise ValueError(f"{path} must be a non-empty JSON list")
    entries = {}
    for n, entry in enumerate(data, 1):
        check_entry(entry, f"{path} entry {n}")
        if entry["id"] in entries:
            raise ValueError(f"{path} lists the id {entry['id']!r} twice")
        entries[entry["id"]] = entry
    return entries


def fetch_row(instance_id, timeout=60):
    """The one dataset row of instance_id. Raises ValueError for zero, many or truncated rows."""
    where = f'"instance_id"=\'{instance_id}\''
    query = urllib.parse.urlencode({"dataset": DATASET, "config": "default", "split": "test", "where": where})
    with urllib.request.urlopen(f"{ROWS_URL}?{query}", timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != 1:
        count = len(rows) if isinstance(rows, list) else 0
        raise ValueError(f"the dataset returned {count} rows for {instance_id}, expected 1")
    if rows[0].get("truncated_cells"):
        raise ValueError(f"the dataset row for {instance_id} has truncated cells")
    row = rows[0].get("row")
    if not isinstance(row, dict) or row.get("instance_id") != instance_id:
        raise ValueError(f"the dataset row is not the row of {instance_id}")
    return row


def check_row(row, entry):
    """Raises ValueError when the row does not match instances.json or lacks a field."""
    if row.get("base_commit") != entry["base_commit"]:
        raise ValueError(f"the dataset base_commit {row.get('base_commit')} differs from instances.json")
    for key in ("problem_statement", "patch", "test_patch"):
        if not isinstance(row.get(key), str):
            raise ValueError(f"the dataset row has no text in {key}")
    for key in ("FAIL_TO_PASS", "PASS_TO_PASS"):
        if key not in row:
            raise ValueError(f"the dataset row has no {key}")


def run_cmd(args, cwd=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)


def checked(run, args, what, cwd=None):
    result = run(args, cwd=cwd)
    if result.returncode:
        lines = (result.stderr or "").strip().splitlines()
        raise ValueError(f"{what} failed: {lines[-1] if lines else 'no output'}")


def make_snapshot(entry, snap, run):
    """A checkout of the base commit only: git init, a depth 1 fetch of that commit, detach at it."""
    shutil.rmtree(snap, ignore_errors=True)
    snap.mkdir(parents=True)
    base = entry["base_commit"]
    checked(run, ["git", "init", "-q", str(snap)], "git init")
    checked(run, ["git", "-C", str(snap), "fetch", "-q", "--depth", "1", entry["repo"], base], f"fetch of {base}")
    checked(run, ["git", "-C", str(snap), "checkout", "-q", "--detach", base], "checkout of the base commit")


def make_venv(entry, venv, run):
    """A uv-managed venv of the entry's Python with its pinned requirements. Raises ValueError."""
    shutil.rmtree(venv, ignore_errors=True)
    checked(run, ["uv", "venv", "--managed-python", "-p", entry["python"], str(venv)], "uv venv")
    python = venv / "bin" / "python"
    checked(run, ["uv", "pip", "install", "--python", str(python), *entry["requirements"]], "uv pip install")
    if not python.exists():
        raise ValueError(f"the venv at {venv} has no python")


def prefetch_one(entry, root, fetch=fetch_row, run=run_cmd):
    """'ready' or 'skipped'. Raises ValueError or OSError; the ready marker is written last."""
    iid = entry["id"]
    data = root / "_data" / iid
    marker = data / READY
    stamp = json.dumps(entry, sort_keys=True)
    if marker.exists() and marker.read_text(encoding="utf-8") == stamp:
        return "skipped"
    marker.unlink(missing_ok=True)
    row = fetch(iid)
    check_row(row, entry)
    data.mkdir(parents=True, exist_ok=True)
    (data / "swe_row.json").write_text(json.dumps(row, indent=2) + "\n", encoding="utf-8")
    (data / "swe_test.patch").write_bytes(row["test_patch"].encode("utf-8"))
    (data / "swe_gold.patch").write_bytes(row["patch"].encode("utf-8"))
    make_snapshot(entry, root / iid, run)
    make_venv(entry, root / "_venv" / iid, run)
    marker.write_text(stamp, encoding="utf-8")
    return "ready"


def main(argv, env=None, fetch=fetch_row, run=run_cmd, check_tools=True):
    """0 when every asked instance is ready, 1 when one failed (named on stderr), 2 when the call is refused."""
    env = os.environ if env is None else env
    try:
        entries = load_instances()
        ids = list(dict.fromkeys(argv)) or list(entries)
        unknown = [i for i in ids if i not in entries]
        if unknown:
            raise ValueError(f"{unknown[0]!r} is not an id in instances.json; known ids: {', '.join(entries)}")
        if check_tools:
            for tool in ("git", "uv"):
                if shutil.which(tool) is None:
                    raise ValueError(f"{tool} is not on PATH")
        root = cache_root(env)
        failed = []
        for iid in ids:
            try:
                print(f"{iid}: {prefetch_one(entries[iid], root, fetch, run)}")
            except (OSError, ValueError) as err:
                failed.append(iid)
                print(f"prefetch: {iid}: {one_line(err)}", file=sys.stderr)
        return 1 if failed else 0
    except (OSError, ValueError) as err:
        print(f"prefetch: refused: {one_line(err)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
