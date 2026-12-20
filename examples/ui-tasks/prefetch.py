#!/usr/bin/env python3
"""Fill the cache with one git snapshot per ui-tasks instance, made from skeletons/ID.

  python3 prefetch.py [ID ...]

$HERD_BENCH_CACHE/ui-tasks/ID (default ~/.cache/herd-bench) becomes a bare git repository whose only commit holds the
skeleton, committed with a fixed author and date, so its sha is the same on every machine. prefetch refuses when it
differs from the instance's base_commit. No network.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASK = HERE.name
FIXED = {"GIT_AUTHOR_NAME": "ui-tasks", "GIT_AUTHOR_EMAIL": "ui-tasks@example.com",
         "GIT_COMMITTER_NAME": "ui-tasks", "GIT_COMMITTER_EMAIL": "ui-tasks@example.com",
         "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
         "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def cache_root(env=None):
    env = os.environ if env is None else env
    return Path(env.get("HERD_BENCH_CACHE") or Path.home() / ".cache" / "herd-bench")


def entries_by_id():
    return {e["id"]: e for e in json.loads((HERE / "instances.json").read_text(encoding="utf-8"))}


def skeleton_commit(ident, gitdir):
    """Write the skeleton's tree and its commit into gitdir; return the commit sha."""
    env = {**os.environ, **FIXED}
    with tempfile.TemporaryDirectory() as tmp:
        idx = {**env, "GIT_INDEX_FILE": str(Path(tmp) / "index"), "GIT_DIR": str(gitdir),
               "GIT_WORK_TREE": str(HERE / "skeletons" / ident)}
        subprocess.run(["git", "add", "-A", "-f", "."], env=idx, check=True, capture_output=True,
                       cwd=HERE / "skeletons" / ident)
        tree = subprocess.run(["git", "write-tree"], env=idx, check=True, capture_output=True, text=True).stdout.strip()
    return subprocess.run(["git", f"--git-dir={gitdir}", "commit-tree", tree, "-m", f"{ident}: skeleton"], env=env,
                          check=True, capture_output=True, text=True).stdout.strip()


def prefetch(entry, root):
    gitdir = root / TASK / entry["id"]
    shutil.rmtree(gitdir, ignore_errors=True)
    gitdir.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "--bare", str(gitdir)], check=True)
    sha = skeleton_commit(entry["id"], gitdir)
    if sha != entry["base_commit"]:
        raise ValueError(f"the skeleton commit is {sha}, instances.json says {entry['base_commit']}")
    subprocess.run(["git", f"--git-dir={gitdir}", "update-ref", "refs/heads/base", sha], check=True)
    return sha


def main(argv=None):
    ids = (sys.argv[1:] if argv is None else argv) or list(entries_by_id())
    entries, failed = entries_by_id(), 0
    for ident in ids:
        try:
            print(f"{ident}: {prefetch(entries[ident], cache_root())}")
        except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as e:
            failed += 1
            print(f"{ident}: refused: {e}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
