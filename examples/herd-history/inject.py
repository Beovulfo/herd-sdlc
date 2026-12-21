#!/usr/bin/env python3
"""Make an injected-bug (adversarial) instance: a regression put into a clean commit, with the tests that catch it
taken out of the base, so the agent has to reproduce the bug from the report alone.

  python3 inject.py SPEC.json [--fix origin/main] [--track adversarial|synthetic]

SPEC.json: {"id", "file", "old", "new", "modules": ["tests.test_x", ...], "prompt", "attack", "kind"}. In a
temporary worktree of the fix commit (the clean code), inject.py

  1. runs the modules on the clean code,
  2. replaces "old" by "new" in "file" (a path under plugin/; old must occur once) and in its generated copy under
     claude-hook-free/: the bug,
  3. runs the modules again: FAIL_TO_PASS is every test that passed clean and does not pass now (none: refused,
     the tests do not see the bug),
  4. removes those test methods from their files, checks that every remaining test passes (the base looks green),
  5. writes the diff as TRACK/ID.patch (adversarial/ by default) and prints the instances.json entry. Its base_commit is the commit
     prefetch.py makes from the fix commit and the patch, with a fixed author and date, so the sha is the same anywhere.

The hidden tests are the fix commit's own test files, so the verifier puts the removed tests back. Track
`adversarial` is for hostile reports; `synthetic` is for production-style regressions reported plainly, whose prompt
states every behaviour the hidden tests check.
"""
import argparse
import ast
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))

from mine import run_modules  # noqa: E402
from prefetch import make_bug_commit  # noqa: E402


def git(*args, cwd=REPO):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def remove_tests(tree, test_ids):
    """Delete the named test methods (cwd::module.Class.method) from their files; returns the changed files."""
    by_file = {}
    for tid in test_ids:
        cwd, dotted = tid.split("::", 1)
        module, cls, method = dotted.rsplit(".", 2)
        rel = (Path(cwd) / (module.replace(".", "/") + ".py")).as_posix()
        if cwd != ".":
            rel = (Path(cwd) / (module.split(".")[-1] + ".py")).as_posix()
        by_file.setdefault(rel, set()).add((cls, method))
    for rel, names in by_file.items():
        path = tree / rel
        lines = path.read_text().split("\n")
        spans = []
        for node in ast.walk(ast.parse("\n".join(lines))):
            if isinstance(node, ast.ClassDef):
                body = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                gone = [n for n in body if (node.name, n.name) in names]
                for n in gone:
                    start = min([n.lineno] + [d.lineno for d in n.decorator_list]) - 1
                    spans.append((start, n.end_lineno, len(gone) == len(node.body) and n is gone[-1]))
        for start, end, emptied in sorted(spans, reverse=True):
            indent = lines[start][:len(lines[start]) - len(lines[start].lstrip())]
            lines[start:end] = [f"{indent}pass"] if emptied else []
        path.write_text("\n".join(lines))
    return sorted(by_file)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("spec")
    ap.add_argument("--fix", default="origin/main")
    ap.add_argument("--track", default="adversarial", choices=("adversarial", "synthetic"))
    ns = ap.parse_args(argv)
    spec = json.loads(Path(ns.spec).read_text())
    fix = git("rev-parse", f"{ns.fix}^{{commit}}").strip()
    modules = [(".", m) for m in spec["modules"]]
    scratch = Path(tempfile.mkdtemp(prefix="herd-inject-"))
    tree = scratch / "tree"
    git("worktree", "add", "--detach", "-f", str(tree), fix)
    try:
        clean = run_modules(tree, modules, scratch, "clean")
        target = tree / spec["file"]
        text = target.read_text()
        if text.count(spec["old"]) != 1:
            raise SystemExit(f"{spec['id']}: 'old' occurs {text.count(spec['old'])} times in {spec['file']}")
        target.write_text(text.replace(spec["old"], spec["new"]))
        copy = tree / "claude-hook-free" / Path(spec["file"]).relative_to("plugin")
        if copy.is_file():  # the generated copy of the plugin would show the clean line
            copy.write_text(copy.read_text().replace(spec["old"], spec["new"]))
        bugged = run_modules(tree, modules, scratch, "bugged")
        f2p = sorted(t for t, o in clean.items() if o == "pass" and bugged.get(t) != "pass")
        if not f2p:
            raise SystemExit(f"{spec['id']}: no test sees the bug")
        test_files = remove_tests(tree, f2p)
        base = run_modules(tree, modules, scratch, "base")
        red = sorted(t for t, o in base.items() if o not in ("pass", "skip"))
        if red:
            raise SystemExit(f"{spec['id']}: tests still fail in the base: {red[:5]}")
        p2p = sorted(t for t, o in base.items() if o == "pass")
        patch = git("diff", cwd=tree)
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=REPO, capture_output=True)
        shutil.rmtree(scratch, ignore_errors=True)
    out = HERE / ns.track / f"{spec['id']}.patch"
    out.parent.mkdir(exist_ok=True)
    out.write_text(patch)
    entry = {"id": spec["id"], "track": ns.track, "kind": spec.get("kind", "bug"), "attack": spec["attack"],
             "split": spec.get("split", "dev"), "repo": "https://github.com/Beovulfo/herd-sdlc.git",
             "fix_commit": fix, "bug_patch": f"{ns.track}/{spec['id']}.patch", "prompt": spec["prompt"],
             "source": "injected bug", "test_files": test_files, "modules": [f".::{m}" for m in spec["modules"]],
             "FAIL_TO_PASS": f2p, "PASS_TO_PASS": p2p}
    entry["base_commit"] = make_bug_commit(REPO / ".git", entry)
    print(json.dumps(entry))
    return 0


if __name__ == "__main__":
    sys.exit(main())
