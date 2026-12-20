"""Real-user cases checked without a model: run the unit tests that guard each case (`tests` in evals/real_user.json).

  python3 evals/real_user.py [--out FILE]

The behaviour evals score a case only with paid live runs. A case whose fix is enforced by Herd's code also names the
unit tests that pin that fix, so a change that undoes it fails here for free. Each case's tests run in one
`python3 -m unittest` process from the repository root. Exit 0 when every listed test passes, 1 when one fails, 2 when
real_user.json names a test that does not exist.
"""
import argparse
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CASES = HERE / "real_user.json"


def load_cases(path=CASES):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def missing_tests(cases):
    """The listed test names that load no test (a typo, or a test renamed or removed), as 'case: name'."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    out = []
    for case in cases:
        for name in case.get("tests", []):
            try:
                suite = unittest.defaultTestLoader.loadTestsFromName(name)
            except (ImportError, AttributeError, ValueError):
                out.append(f"{case['id']}: {name}")
                continue
            if suite.countTestCases() == 0 or any(type(t).__name__ == "_FailedTest" for t in _flat(suite)):
                out.append(f"{case['id']}: {name}")
    return out


def _flat(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _flat(item)
        else:
            yield item


def run_case(case, timeout=600):
    """(passed, last line of the unittest output) for one case's tests."""
    p = subprocess.run([sys.executable, "-m", "unittest", "-q", *case["tests"]], cwd=ROOT, capture_output=True,
                       text=True, timeout=timeout)
    lines = [ln for ln in p.stderr.splitlines() if ln.strip()]
    return p.returncode == 0, (lines[-1] if lines else f"exit {p.returncode}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--out", help="also write the table to this file")
    ns = ap.parse_args(argv)
    cases = load_cases()
    missing = missing_tests(cases)
    if missing:
        print("refused: real_user.json names tests that do not exist: " + "; ".join(missing), file=sys.stderr)
        return 2
    rows = ["| Case | Status | Unit tests | Result |", "| --- | --- | --- | --- |"]
    failed = 0
    for case in cases:
        if not case.get("tests"):
            rows.append(f"| {case['id']} | {case['status']} | none | n/a |")
            continue
        passed, last = run_case(case)
        failed += not passed
        rows.append(f"| {case['id']} | {case['status']} | {', '.join(case['tests'])} | "
                    f"{'pass' if passed else 'FAIL'} ({last}) |")
    scored = sum(1 for c in cases if c.get("tests"))
    text = (f"Real-user cases with unit tests: {scored - failed} of {scored} pass.\n\n" + "\n".join(rows) + "\n")
    if ns.out:
        Path(ns.out).write_text(text, encoding="utf-8")
    print(text, end="")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
