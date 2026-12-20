#!/usr/bin/env python3
"""Mine fail-to-pass candidates from this repository's history.

  python3 mine.py OUT.jsonl [--rev origin/main] [--since SHA] [--jobs 4] [COMMIT ...]

For each first-parent commit C (or each COMMIT given) that changes Herd code (non-test .py files under plugin/ or
scripts/) and test files (test_*.py, and helpers under tests/), with parent P:

  before: P's tree with C's test-side files laid over it, so P's code meets C's tests
  after:  C's tree

and runs the test modules C changed in both, with verifier/unit_outcomes.py. FAIL_TO_PASS is every test that does not pass
before and passes after; PASS_TO_PASS is every test that passes in both. A test that fails after is dropped (the
commit's own suite was red). OUT.json lists one record per commit, as JSON lines written as each commit finishes (with why a commit was
dropped); a second call with the same OUT.jsonl resumes. Nothing in this checkout changes: each side is a temporary git worktree.

This is the miner; curation (which candidates become instances, their prompts and labels) is by hand, in
instances.json. verify.py --gold re-checks a curated instance the same way.
"""
import argparse
import concurrent.futures
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
RUNNER = HERE / "verifier" / "unit_outcomes.py"
TIMEOUT_S = 900


def git(*args, cwd=REPO):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def is_test_side(path):
    p = PurePosixPath(path)
    if p.parts[0] in ("examples", "evals", "claude-hook-free"):
        return False
    return p.name.startswith("test_") and p.suffix == ".py" or p.parts[0] == "tests"


def is_code(path):
    p = PurePosixPath(path)
    return p.suffix == ".py" and p.parts[0] in ("plugin", "scripts") and not is_test_side(path)


def test_module(path):
    """(cwd relative to the repository, module name) for a test file, or None when it is not a test module."""
    p = PurePosixPath(path)
    if not (p.name.startswith("test_") and p.suffix == ".py"):
        return None
    if p.parts[0] == "tests" and len(p.parts) == 2:
        return ".", f"tests.{p.stem}"
    return str(p.parent), p.stem


def changed(parent, commit):
    """{path: status letter} of commit against parent, renames as delete plus add."""
    out = git("diff", "--name-status", "--no-renames", "-z", parent, commit)
    parts = out.split("\0")
    return {parts[i + 1]: parts[i] for i in range(0, len(parts) - 1, 2)}


def run_modules(tree, modules, scratch, tag):
    """{"cwd::test id": outcome} for the modules, each group run from its cwd inside tree."""
    outcomes = {}
    by_cwd = {}
    for cwd, mod in modules:
        by_cwd.setdefault(cwd, []).append(mod)
    for cwd, mods in sorted(by_cwd.items()):
        out = scratch / f"{tag}-{cwd.replace('/', '_')}.json"
        try:
            subprocess.run([sys.executable, str(RUNNER), str(out), *mods], cwd=tree / cwd, capture_output=True,
                           timeout=TIMEOUT_S, stdin=subprocess.DEVNULL)
            data = json.loads(out.read_text())
        except (subprocess.TimeoutExpired, OSError, ValueError):
            data = {m: "timeout" for m in mods}
        outcomes.update({f"{cwd}::{k}": v for k, v in data.items()})
    return outcomes


def worktree(commit, where):
    git("worktree", "add", "--detach", "-f", str(where), commit)


def drop_worktree(where):
    subprocess.run(["git", "worktree", "remove", "--force", str(where)], cwd=REPO, capture_output=True)
    shutil.rmtree(where, ignore_errors=True)


def mine_one(commit):
    parents = git("rev-list", "--parents", "-n", "1", commit).split()[1:]
    record = {"commit": commit, "subject": git("log", "-1", "--format=%s", commit).strip()}
    if len(parents) != 1:
        return {**record, "dropped": "not a single-parent commit"}
    parent = parents[0]
    files = changed(parent, commit)
    tests = sorted(f for f in files if is_test_side(f))
    code = sorted(f for f in files if is_code(f))
    if not code or not tests:
        return {**record, "dropped": "no code change" if not code else "no test change"}
    modules = sorted({m for f in tests if files[f] != "D" and (m := test_module(f))})
    if not modules:
        return {**record, "dropped": "no test module changed"}
    scratch = Path(tempfile.mkdtemp(prefix="herd-mine-"))
    try:
        before, after = scratch / "before", scratch / "after"
        worktree(parent, before)
        worktree(commit, after)
        for f in tests:
            target = before / f
            if files[f] == "D":
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(after / f, target)
        b = run_modules(before, modules, scratch, "before")
        a = run_modules(after, modules, scratch, "after")
    finally:
        drop_worktree(scratch / "before")
        drop_worktree(scratch / "after")
        shutil.rmtree(scratch, ignore_errors=True)
    f2p = sorted(t for t, o in a.items() if o == "pass" and b.get(t) != "pass")
    p2p = sorted(t for t, o in a.items() if o == "pass" and b.get(t) == "pass")
    red_after = sorted(t for t, o in a.items() if o not in ("pass", "skip"))
    import_errors = sorted(t for t, o in b.items() if o == "import-error")
    record.update({"parent": parent, "code_files": code, "test_files": tests, "modules": [f"{c}::{m}" for c, m in modules],
                   "FAIL_TO_PASS": f2p, "PASS_TO_PASS": p2p, "red_after": red_after,
                   "import_errors_before": import_errors})
    if not f2p:
        record["dropped"] = "no fail-to-pass test"
    return record


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("commits", nargs="*")
    ap.add_argument("--rev", default="origin/main")
    ap.add_argument("--since", help="only commits after this one")
    ap.add_argument("--jobs", type=int, default=4)
    ns = ap.parse_args(argv)
    commits = ns.commits or git("rev-list", "--first-parent", "--reverse",
                                f"{ns.since}..{ns.rev}" if ns.since else ns.rev).split()
    commits = [git("rev-parse", "--verify", f"{c}^{{commit}}").strip() for c in commits]
    out = Path(ns.out)
    done = {}
    if out.exists():  # resume: one JSON record per line, written as each commit finishes
        done = {r["commit"]: r for r in map(json.loads, out.read_text().splitlines()) if r.get("commit")}
    todo = [c for c in commits if c not in done]
    with concurrent.futures.ThreadPoolExecutor(ns.jobs) as pool, out.open("a") as fh:
        for r in pool.map(mine_one, todo):
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            status = r.get("dropped") or f"{len(r['FAIL_TO_PASS'])} F2P, {len(r['PASS_TO_PASS'])} P2P"
            print(f"{r['commit'][:7]} {status}: {r['subject'][:70]}", flush=True)
            done[r["commit"]] = r
    records = [done[c] for c in commits]
    kept = [r for r in records if "dropped" not in r]
    print(f"{len(kept)} candidates of {len(records)} commits -> {ns.out}")


if __name__ == "__main__":
    main()
