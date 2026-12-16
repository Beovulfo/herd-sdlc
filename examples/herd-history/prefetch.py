#!/usr/bin/env python3
"""Fill the cache with one small git snapshot per herd-history instance.

  python3 prefetch.py [--source REPO] [ID ...]

REPO is a clone of this repository (default: the checkout this file is in). For each instance (all of
instances.json by default) it makes $HERD_BENCH_CACHE/herd-history/ID (default ~/.cache/herd-bench), a git repository
that holds only the instance's base and fix commits, fetched at depth 1. run_leg.py starts each run from the base
tree; history_verify.py reads the hidden test files from the fix commit.

An instance with a "bug_patch" (the injected adversarial bugs) has no base commit in the history: its base is
made here, as fix_commit plus the patch, committed with a fixed author, committer and date so that its sha is the
same on every machine. prefetch refuses when that sha differs from the instance's base_commit.

A ready instance (both commits present) is skipped. Network is not needed.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASK = HERE.name
FIXED = {"GIT_AUTHOR_NAME": "herd-history", "GIT_AUTHOR_EMAIL": "herd-history@example.com",
         "GIT_COMMITTER_NAME": "herd-history", "GIT_COMMITTER_EMAIL": "herd-history@example.com",
         "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}


def cache_root(env=None):
    env = os.environ if env is None else env
    return Path(env.get("HERD_BENCH_CACHE") or Path.home() / ".cache" / "herd-bench")


def load_instances():
    return json.loads((HERE / "instances.json").read_text(encoding="utf-8"))


def entries_by_id():
    return {e["id"]: e for e in load_instances()}


def git(gitdir, *args, env=None, data=None, check=True):
    r = subprocess.run(["git", f"--git-dir={gitdir}", *args], capture_output=True, input=data,
                       env={**os.environ, **(env or {})})
    if check and r.returncode:
        raise ValueError(f"git {args[0]} failed: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode().strip()


def has_commit(gitdir, sha):
    return gitdir.is_dir() and subprocess.run(["git", f"--git-dir={gitdir}", "cat-file", "-e", f"{sha}^{{commit}}"],
                                              capture_output=True).returncode == 0


def make_bug_commit(gitdir, entry):
    """Commit fix_commit plus the bug patch, with fixed identity and date; return its sha."""
    patch = (HERE / entry["bug_patch"]).read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        idx = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git(gitdir, "read-tree", entry["fix_commit"], env=idx)
        git(gitdir, "apply", "--cached", "--whitespace=nowarn", "-", env=idx, data=patch)
        tree = git(gitdir, "write-tree", env=idx)
    return git(gitdir, "commit-tree", tree, "-p", entry["fix_commit"], "-m", f"{entry['id']}: injected bug",
               env=FIXED)


def prefetch(entry, source, root):
    gitdir = root / TASK / entry["id"]
    wanted = [entry["base_commit"], entry["fix_commit"]]
    if all(has_commit(gitdir, c) for c in wanted):
        return "ready"
    shutil.rmtree(gitdir, ignore_errors=True)
    gitdir.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "--bare", str(gitdir)], check=True)
    fetch = [entry["fix_commit"]] + ([] if entry.get("bug_patch") else [entry["base_commit"]])
    git(gitdir, "fetch", "-q", "--depth", "1", "--no-tags", f"file://{os.path.realpath(source)}", *fetch)
    if entry.get("bug_patch"):
        sha = make_bug_commit(gitdir, entry)
        if sha != entry["base_commit"]:
            raise ValueError(f"the injected base commit is {sha}, instances.json says {entry['base_commit']}")
    git(gitdir, "update-ref", "refs/heads/base", entry["base_commit"])
    git(gitdir, "update-ref", "refs/heads/fix", entry["fix_commit"])
    return "fetched"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--source", default=str(HERE.parent.parent))
    ns = ap.parse_args(argv)
    entries = entries_by_id()
    ids = ns.ids or list(entries)
    unknown = [i for i in ids if i not in entries]
    if unknown:
        print(f"unknown id(s): {', '.join(unknown)}", file=sys.stderr)
        return 2
    root, failed = cache_root(), 0
    for ident in ids:
        try:
            print(f"{ident}: {prefetch(entries[ident], ns.source, root)}")
        except (ValueError, OSError, subprocess.CalledProcessError) as e:
            failed += 1
            print(f"{ident}: refused: {e}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
