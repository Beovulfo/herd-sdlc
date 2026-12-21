"""Hidden pass-to-pass tests: the PASS_TO_PASS tests a case scores that do not exist in its starting code.

The fix commit added them and they pass on the old code, so they count as "pass to pass", yet neither the agent
nor Herd's regression check can see them: only the prompt can say what they check. herd-184 was a false done on
every version from 0.21.3 to 0.24.11 because its prompt did not (2026-12-21). Each such test is listed in the case's
`hidden_pass_to_pass` field in instances.json with its review: `stated` (the prompt says what it checks) or
`unchanged` (it checks behaviour the request does not touch).

  python3 hidden_tests.py           # list them
  python3 hidden_tests.py --check   # exit 1 when instances.json does not list exactly these (needs the commits)
"""
import argparse
import ast
import json
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent  # the cases are commits of this repository
REVIEWS = ("stated", "unchanged")


def _git(*args):
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True)


def available(entry):
    return not _git("cat-file", "-e", f"{entry['fix_commit']}^{{commit}}").returncode and (
        entry.get("bug_patch") or not _git("cat-file", "-e", f"{entry['base_commit']}^{{commit}}").returncode)


def _reader(entry, tmp):
    """path -> text of the starting code: the base commit, or the fix commit with the case's bug patch applied."""
    if not entry.get("bug_patch"):
        return lambda path: (lambda r: None if r.returncode else r.stdout.decode(errors="replace"))(
            _git("show", f"{entry['base_commit']}:{path}"))
    with tarfile.open(fileobj=BytesIO(_git("archive", "--format=tar", entry["fix_commit"]).stdout)) as tar:
        tar.extractall(tmp, filter="data")
    subprocess.run(["git", "apply", str(HERE / entry["bug_patch"])], cwd=tmp, check=True, capture_output=True)
    return lambda path: (Path(tmp) / path).read_text(errors="replace") if (Path(tmp) / path).is_file() else None


def _defined(text):
    """{(class, method)} a test file defines; empty when it does not parse."""
    try:
        tree = ast.parse(text or "")
    except SyntaxError:
        return set()
    return {(n.name, m.name) for n in ast.walk(tree) if isinstance(n, ast.ClassDef)
            for m in ast.walk(n) if isinstance(m, ast.FunctionDef)}


def hidden(entry):
    """The case's PASS_TO_PASS tests (as `module.Class.test`) that its starting code does not define."""
    p2p = entry["PASS_TO_PASS"]
    p2p = ast.literal_eval(p2p) if isinstance(p2p, str) else p2p
    with tempfile.TemporaryDirectory() as tmp:
        read, out, defined = _reader(entry, tmp), [], {}
        for test in p2p:
            name = test.split("::", 1)[-1]
            *mod, cls, func = name.split(".")
            path = "/".join(mod) + ".py"
            if path not in defined:
                defined[path] = _defined(read(path))
            if (cls, func) not in defined[path]:
                out.append(name)
    return sorted(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ns = ap.parse_args(argv)
    bad = 0
    for entry in json.loads((HERE / "instances.json").read_text(encoding="utf-8")):
        if not available(entry):
            print(f"{entry['id']}: commits not here (fetch the full history)", file=sys.stderr)
            bad += ns.check
            continue
        found, listed = hidden(entry), sorted(entry.get("hidden_pass_to_pass", {}))
        for name in found:
            print(f"{entry['id']}\t{name}\t{entry.get('hidden_pass_to_pass', {}).get(name, 'NOT REVIEWED')}")
        if ns.check and found != listed:
            print(f"{entry['id']}: instances.json lists {listed}, the starting code lacks {found}", file=sys.stderr)
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
