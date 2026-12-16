#!/usr/bin/env python3
"""Score the work of a run on one ui-tasks instance with hidden headless-browser checks.

  python3 ui_verify.py RUN_WORK ID [--json]
  python3 ui_verify.py --gold ID [--json]

RUN_WORK's index.html is opened from a copy of the folder (RUN_WORK is never changed) in headless Chromium through
verifier/ui_checks.cjs, which finds every element the way a user does: by label, role and accessible name. --gold
scores the hidden reference solution. Needs node and the playwright package (npm install -g playwright, then
npx playwright install chromium); this is a scoring dependency only, Herd itself stays standard library.

Stdout is one line, "ID resolved=yes|no CHECKS p/n", or with --json one object in the history verifier's shape
(fail_to_pass holds the checks; there are no pass-to-pass tests). Exit 0 for either answer; a refusal prints one line
on stderr and exits 2.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKS = HERE / "verifier" / "ui_checks.cjs"


def score(ident, folder):
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "work"
        shutil.copytree(folder, copy, symlinks=False, ignore=shutil.ignore_patterns(".git", ".herd", "node_modules"))
        if not (copy / "index.html").is_file():
            raise ValueError(f"{folder} has no index.html")
        r = subprocess.run(["node", str(CHECKS), ident, str(copy / "index.html")], capture_output=True, text=True,
                           timeout=300)
    if r.returncode:
        raise ValueError((r.stderr.strip().splitlines() or ["the browser checks failed to run"])[-1])
    checks = json.loads(r.stdout)["checks"]
    ok = [c for c in checks if c["ok"]]
    return {"id": ident, "resolved": len(ok) == len(checks), "fail_to_pass": [len(ok), len(checks)],
            "pass_to_pass": [0, 0], "failing": [f"{c['name']}: {c['detail']}" for c in checks if not c["ok"]],
            "tests_weakened": [], "code_lines_changed": None, "gold_code_lines_changed": None}


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    try:
        if args[:1] == ["--gold"] and len(args) == 2:
            ident, folder = args[1], HERE / "verifier" / "reference" / args[1]
        elif len(args) == 2:
            folder, ident = Path(args[0]), args[1]
        else:
            raise ValueError("give RUN_WORK ID, or --gold ID")
        known = {e["id"] for e in json.loads((HERE / "instances.json").read_text(encoding="utf-8"))}
        if ident not in known:
            raise ValueError(f"{ident!r} is not an id in instances.json")
        result = score(ident, folder)
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    f = result["fail_to_pass"]
    print(json.dumps(result, sort_keys=True) if as_json else
          f"{ident} resolved={'yes' if result['resolved'] else 'no'} CHECKS {f[0]}/{f[1]}")
    for line in result["failing"]:
        print(f"failing: {line}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
