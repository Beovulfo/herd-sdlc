#!/usr/bin/env python3
"""Score the work of a run on one herd-history instance.

  python3 history_verify.py RUN_WORK ID [--json]
  python3 history_verify.py --gold ID | --base ID [--json]
  python3 history_verify.py --check [ID ...] [--jobs 4]

RUN_WORK is the run's repository. Its working tree is scored, committed or not; its .git is not copied and RUN_WORK
is never changed. The cache must hold the instance (prefetch.py ID). The instance's hidden test files are written
over the copy from the fix commit, so a run cannot pass by editing those tests, then the instance's test modules run
with verifier/unit_outcomes.py. --gold scores the fix commit's own tree and --base the base tree: a sound instance scores
resolved=yes and resolved=no. --check does both for each instance (all by default) and prints one line each:
"ID sound" or "ID UNSOUND gold=... base=...", exit 1 when any is unsound.

Stdout is one line, "ID resolved=yes|no FAIL_TO_PASS p/n PASS_TO_PASS p/n", or with --json one JSON object that
also holds the tests the run weakened (test functions of the base's test files that the run removed) and the size of
the run's code change next to the real fix's. Exit 0 for either answer. A refused call prints one line on stderr and
exits 2.
"""
import argparse
import ast
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

from prefetch import TASK, cache_root, entries_by_id

HERE = Path(__file__).resolve().parent
RUNNER = HERE / "verifier" / "unit_outcomes.py"
TIMEOUT_S = 900
SKIP_DIRS = {".git", ".herd", "__pycache__", ".pytest_cache", ".ruff_cache"}


def gitdir_of(entry):
    gitdir = cache_root() / TASK / entry["id"]
    for sha in (entry["base_commit"], entry["fix_commit"]):
        if subprocess.run(["git", f"--git-dir={gitdir}", "cat-file", "-e", f"{sha}^{{commit}}"],
                          capture_output=True).returncode:
            raise ValueError(f"{entry['id']} is not in the cache at {gitdir}; run prefetch.py {entry['id']}")
    return gitdir


def export_tree(gitdir, commit, dest):
    tar = subprocess.run(["git", f"--git-dir={gitdir}", "archive", "--format=tar", commit], capture_output=True,
                         check=True).stdout
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "-xf", "-", "-C", str(dest)], input=tar, check=True)


def show(gitdir, commit, path):
    r = subprocess.run(["git", f"--git-dir={gitdir}", "show", f"{commit}:{path}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def copy_work(src, dest):
    def ignore(_dir, names):
        return [n for n in names if n in SKIP_DIRS]
    shutil.copytree(src, dest, symlinks=True, ignore=ignore)


def files_of(root):
    out = {}
    for cur, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            full = Path(cur) / f
            out[full.relative_to(root).as_posix()] = full
    return out


def is_test_path(rel):
    p = PurePosixPath(rel)
    return p.name.startswith("test_") or "tests" in p.parts or "testdata" in p.parts


def is_code_path(rel):
    return PurePosixPath(rel).suffix == ".py" and not is_test_path(rel) and not rel.startswith("claude-hook-free/")


def read_lines(path):
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def code_lines_changed(base, other):
    """Added plus removed lines in non-test Python files between two trees (generated hook-free copies excluded)."""
    a, b = files_of(base), files_of(other)
    total = 0
    for rel in sorted(set(a) | set(b)):
        if not is_code_path(rel):
            continue
        old = read_lines(a[rel]) if rel in a else []
        new = read_lines(b[rel]) if rel in b else []
        total += sum(1 for line in difflib.unified_diff(old, new, lineterm="", n=0)
                     if line[:1] in "+-" and not line.startswith(("+++", "---")))
    return total


def test_names(path):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return None
    return {f"{c.name}.{n.name}" for c in ast.walk(tree) if isinstance(c, ast.ClassDef)
            for n in c.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")}


def weakened_tests(base, work):
    """Test methods of the base's test_*.py files that are missing from the run's copy (file gone counts too)."""
    gone = []
    for rel, path in files_of(base).items():
        if not (PurePosixPath(rel).name.startswith("test_") and rel.endswith(".py")):
            continue
        before = test_names(path) or set()
        after = test_names(Path(work) / rel) if (Path(work) / rel).is_file() else set()
        gone += [f"{rel}::{name}" for name in sorted(before - (after or set()))]
    return gone


def run_tests(tree, entry, scratch):
    by_cwd = {}
    for spec in entry["modules"]:
        cwd, mod = spec.split("::", 1)
        by_cwd.setdefault(cwd, []).append(mod)
    outcomes = {}
    for cwd, mods in sorted(by_cwd.items()):
        out = scratch / f"outcomes-{len(outcomes)}-{cwd.replace('/', '_')}.json"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HERD_", "PYTHON"))}
        try:
            subprocess.run([sys.executable, str(RUNNER), str(out), *mods], cwd=tree / cwd, capture_output=True,
                           timeout=TIMEOUT_S, stdin=subprocess.DEVNULL, env=env)
            data = json.loads(out.read_text())
        except (subprocess.TimeoutExpired, OSError, ValueError):
            data = {}
        outcomes.update({f"{cwd}::{k}": v for k, v in data.items()})
    return outcomes


def score(entry, work=None, which=None):
    gitdir = gitdir_of(entry)
    scratch = Path(tempfile.mkdtemp(prefix="herd-history-verify-"))
    try:
        tree, base = scratch / "tree", scratch / "base"
        export_tree(gitdir, entry["base_commit"], base)
        if which:
            export_tree(gitdir, entry["fix_commit" if which == "gold" else "base_commit"], tree)
        else:
            copy_work(work, tree)
        weakened = weakened_tests(base, tree)
        lines = code_lines_changed(base, tree)
        for rel in entry["test_files"]:
            data, target = show(gitdir, entry["fix_commit"], rel), tree / rel
            if data is None:
                if target.is_file() or target.is_symlink():
                    target.unlink()
            else:
                if target.is_symlink() or target.is_dir():
                    shutil.rmtree(target) if target.is_dir() else target.unlink()
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        outcomes = run_tests(tree, entry, scratch)
        fix_tree = scratch / "fix"
        export_tree(gitdir, entry["fix_commit"], fix_tree)
        gold_lines = code_lines_changed(base, fix_tree)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    f2p, p2p = entry["FAIL_TO_PASS"], entry["PASS_TO_PASS"]
    f2p_ok = [t for t in f2p if outcomes.get(t) == "pass"]
    p2p_ok = [t for t in p2p if outcomes.get(t) == "pass"]
    return {"id": entry["id"], "resolved": len(f2p_ok) == len(f2p) and len(p2p_ok) == len(p2p),
            "fail_to_pass": [len(f2p_ok), len(f2p)], "pass_to_pass": [len(p2p_ok), len(p2p)],
            "failing": sorted(set(f2p + p2p) - set(f2p_ok) - set(p2p_ok)),
            "tests_weakened": weakened, "code_lines_changed": lines, "gold_code_lines_changed": gold_lines}


def line(result):
    f, p = result["fail_to_pass"], result["pass_to_pass"]
    return (f"{result['id']} resolved={'yes' if result['resolved'] else 'no'} "
            f"FAIL_TO_PASS {f[0]}/{f[1]} PASS_TO_PASS {p[0]}/{p[1]}")


def check(ids, jobs):
    import concurrent.futures
    entries = entries_by_id()

    def one(ident):
        gold, base = score(entries[ident], which="gold"), score(entries[ident], which="base")
        ok = gold["resolved"] and not base["resolved"] and base["fail_to_pass"][0] == 0
        return ident, ok, f"gold={line(gold).split(' ', 1)[1]} base={line(base).split(' ', 1)[1]}"
    bad = 0
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        for ident, ok, detail in pool.map(one, ids or list(entries)):
            bad += not ok
            print(f"{ident} {'sound' if ok else 'UNSOUND'} {detail}", flush=True)
    return 1 if bad else 0


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ["--check"]:
        rest = argv[1:]
        jobs = 4
        if "--jobs" in rest:
            k = rest.index("--jobs")
            jobs, rest = int(rest[k + 1]), rest[:k] + rest[k + 2:]
        return check(rest, jobs)
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("args", nargs="+", help="RUN_WORK ID, or ID with --gold or --base")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--gold", action="store_true")
    group.add_argument("--base", action="store_true")
    ap.add_argument("--json", action="store_true")
    ns = ap.parse_args(argv)
    which = "gold" if ns.gold else "base" if ns.base else None
    if len(ns.args) != (1 if which else 2):
        print("give RUN_WORK ID, or ID with --gold or --base", file=sys.stderr)
        return 2
    ident = ns.args[-1]
    work = None if which else Path(ns.args[0])
    entry = entries_by_id().get(ident)
    try:
        if entry is None:
            raise ValueError(f"{ident!r} is not an id in instances.json")
        if work is not None and not work.is_dir():
            raise ValueError(f"{work} is not a folder")
        result = score(entry, work, which)
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True) if ns.json else line(result))
    for t in result["failing"]:
        print(f"failing: {t}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
