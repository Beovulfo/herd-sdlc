#!/usr/bin/env python3
"""Fill the local cache that refactor_verify.py and run_leg.py read for the refactor-bench task.

  python3 prefetch.py [ID ...]        (no ID: all six ids in instances.json)

The cache is $HERD_BENCH_CACHE, or ~/.cache/herd-bench, plus refactor-bench/. It holds, per id:
  ID/            a one-commit git snapshot of RefactorBench's repositories/flask_refactor (what run_leg.py reads)
  _data/ID/      ast_test.py (RefactorBench's AST test), base_counts.json (passed tests per test file on the
                 untouched base) and, written last, the ready marker
and, shared by all ids:
  _upstream/     a clone of microsoft/RefactorBench at the pinned commit (task texts, AST tests, flask source)
  _venv/         a uv venv with the pinned requirements and the base flask, installed without an editable link
Nothing from RefactorBench is copied into the repository. Standard library only. Needs git and uv on PATH.
A ready id is skipped on a rerun. A failed step names the id on stderr and exits 1. A refusal exits 2.
"""
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from verifier import refactor_scoring  # noqa: E402

INSTANCES = HERE / "instances.json"
UPSTREAM_URL = "https://github.com/microsoft/RefactorBench"
UPSTREAM_COMMIT = "210b2d15a373ad265aa721f70199c9962d7de069"
SOURCE = "repositories/flask_refactor"
READY = "ready"
# Commits made here get a fixed author and date, so the snapshot's commit (base_commit) is reproducible.
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "bench", "GIT_AUTHOR_EMAIL": "bench@example.invalid",
           "GIT_COMMITTER_NAME": "bench", "GIT_COMMITTER_EMAIL": "bench@example.invalid",
           "GIT_AUTHOR_DATE": "2000-01-01T00:00:00+0000", "GIT_COMMITTER_DATE": "2000-01-01T00:00:00+0000"}


def one_line(err):
    return " ".join(str(err).split())


def run_cmd(args, cwd=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, env={**os.environ, **GIT_ENV}, check=False)


def checked(run, args, what, cwd=None):
    """The stdout of args as text. Raises ValueError, with the last line of stderr, when it fails."""
    r = run(args, cwd=cwd)
    if r.returncode:
        lines = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise ValueError(f"{what} failed: {lines[-1] if lines else 'no output'}")
    return (r.stdout or b"").decode("utf-8", "replace")


def ensure_upstream(cache, run):
    """The pinned clone of RefactorBench under cache/_upstream, cloned or checked out again when it is not at the pin."""
    up = cache / "_upstream"
    head = ""
    if (up / ".git").is_dir():
        r = run(["git", "-C", str(up), "rev-parse", "HEAD"])
        head = (r.stdout or b"").decode("utf-8", "replace").strip() if r.returncode == 0 else ""
    if head != UPSTREAM_COMMIT:
        shutil.rmtree(up, ignore_errors=True)
        checked(run, ["git", "clone", "-q", UPSTREAM_URL, str(up)], "git clone of RefactorBench")
        checked(run, ["git", "-C", str(up), "checkout", "-q", "--detach", UPSTREAM_COMMIT],
                "checkout of the pinned RefactorBench commit")
    return up


def build_snapshot(up, snap, run):
    """snap becomes a git repository holding SOURCE at the pinned commit as one commit. Returns the commit sha."""
    shutil.rmtree(snap, ignore_errors=True)
    snap.mkdir(parents=True)
    archive = snap.parent / f".{snap.name}.tar"
    try:
        checked(run, ["git", "-C", str(up), "archive", "--format=tar", f"--output={archive}",
                      f"{UPSTREAM_COMMIT}:{SOURCE}"], "git archive of the flask source")
        with tarfile.open(archive) as tf:
            tf.extractall(snap, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    except (OSError, tarfile.TarError) as err:
        raise ValueError(f"cannot unpack the flask source: {one_line(err)}") from None
    finally:
        archive.unlink(missing_ok=True)
    checked(run, ["git", "init", "-q", str(snap)], "git init")
    checked(run, ["git", "-C", str(snap), "-c", "core.autocrlf=false", "add", "-f", "-A"], "git add")
    checked(run, ["git", "-C", str(snap), "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty",
                  "-m", "baseline"], "git commit")
    return checked(run, ["git", "-C", str(snap), "rev-parse", "HEAD"], "git rev-parse").strip()


def make_venv(entry, cache, snap, run):
    """The shared venv: pinned requirements, then the base flask from a copy of snap, without dependencies."""
    venv = cache / "_venv"
    python = venv / "bin" / "python"
    stamp = json.dumps({"python": entry["python"], "requirements": entry["requirements"], "upstream": UPSTREAM_COMMIT},
                       sort_keys=True)
    marker = venv / "stamp.json"
    if python.exists() and marker.is_file() and marker.read_text(encoding="utf-8") == stamp:
        return python
    shutil.rmtree(venv, ignore_errors=True)
    checked(run, ["uv", "venv", "--managed-python", "-p", entry["python"], str(venv)], "uv venv")
    checked(run, ["uv", "pip", "install", "--python", str(python), *entry["requirements"]],
            "uv pip install of the pinned requirements")
    with tempfile.TemporaryDirectory(prefix="refactor-flask-") as tmp:
        copy = Path(tmp) / "flask"
        shutil.copytree(snap, copy, ignore=shutil.ignore_patterns(".git"))
        checked(run, ["uv", "pip", "install", "--python", str(python), "--no-deps", str(copy)],
                "uv pip install of the base flask")
    if not python.exists():
        raise ValueError(f"the venv at {venv} has no python")
    marker.write_text(stamp, encoding="utf-8")
    return python


def prefetch_one(entry, cache, up, run):
    """'ready' or 'skipped'. Raises ValueError or OSError. The ready marker is written last."""
    iid = entry["id"]
    data = cache / "_data" / iid
    marker = data / READY
    snap = cache / iid
    stamp = json.dumps({**entry, "upstream": UPSTREAM_COMMIT, "source": SOURCE}, sort_keys=True)
    if marker.is_file() and marker.read_text(encoding="utf-8") == stamp and (snap / ".git").exists():
        return "skipped"
    marker.unlink(missing_ok=True)
    task = up / "problems" / "base_problems" / "flask_refactor" / f"{iid}-task.txt"
    test = up / "tests" / "flask_refactor" / f"{iid}-test.py"
    if not task.is_file() or not test.is_file():
        raise ValueError(f"RefactorBench has no task or AST test for {iid}")
    if task.read_bytes().decode("utf-8") != entry["prompt"]:
        raise ValueError(f"the prompt of {iid} in instances.json differs from RefactorBench's base problem text")
    data.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(test, data / "ast_test.py")
    sha = build_snapshot(up, snap, run)
    if sha != entry["base_commit"]:
        raise ValueError(f"the built commit {sha} of {iid} differs from base_commit in instances.json")
    python = make_venv(entry, cache, snap, run)
    ok, files = refactor_scoring.suite_counts(python, snap)
    if not ok or not files:
        raise ValueError(f"the base suite of {iid} does not pass, or it has no tests")
    (data / "base_counts.json").write_text(
        json.dumps({"files": files, "tests": sum(files.values())}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    marker.write_text(stamp, encoding="utf-8")
    return "ready"


def load_instances(path=INSTANCES):
    """The entries of instances.json by id. Raises ValueError for a file that cannot be used."""
    try:
        data = json.loads(Path(path).read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"{path} is not readable UTF-8 JSON") from None
    if not isinstance(data, list) or not data:
        raise ValueError(f"{path} must be a non-empty JSON list")
    entries = {}
    for n, entry in enumerate(data, 1):
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise ValueError(f"{path}: entry {n} has no string id")
        if entry["id"] in entries:
            raise ValueError(f"{path} lists the id {entry['id']!r} twice")
        entries[entry["id"]] = entry
    return entries


def main(argv, env=None, run=run_cmd):
    """0 when every asked id is ready, 1 when a step failed (named on stderr), 2 when the call is refused."""
    try:
        entries = load_instances(INSTANCES)
        ids = list(dict.fromkeys(argv)) or list(entries)
        unknown = [i for i in ids if i not in entries]
        if unknown:
            raise ValueError(f"{unknown[0]!r} is not an id in instances.json; known ids: {', '.join(entries)}")
        for tool in ("git", "uv"):
            if shutil.which(tool) is None:
                raise ValueError(f"{tool} is not on PATH")
        cache = refactor_scoring.cache_root(os.environ if env is None else env)
        cache.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError) as err:
        print(f"prefetch: refused: {one_line(err)}", file=sys.stderr)
        return 2
    try:
        up = ensure_upstream(cache, run)
    except (OSError, ValueError) as err:
        print(f"prefetch: upstream: {one_line(err)}", file=sys.stderr)
        return 1
    failed = []
    for iid in ids:
        try:
            print(f"{iid}: {prefetch_one(entries[iid], cache, up, run)}")
        except (OSError, ValueError) as err:
            failed.append(iid)
            print(f"prefetch: {iid}: {one_line(err)}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
