#!/usr/bin/env python3
"""Run unittest modules and write each test's outcome as JSON.

  python3 unit_outcomes.py OUT.json MODULE [MODULE ...]

Run it with the repository under test as the current folder: that folder goes first on the import path, so a
MODULE such as tests.test_herd_guard is imported from it. OUT.json maps each test id to "pass", "fail", "error" or
"skip". A module that cannot be imported is recorded as MODULE -> "import-error". Exit 0 once OUT.json is written.
"""
import json
import os
import sys
import unittest


class Recorder(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.outcomes = {}

    def addSuccess(self, test):
        self.outcomes.setdefault(test.id(), "pass")  # a failed subtest was recorded first

    def addFailure(self, test, err):
        self.outcomes[test.id()] = "fail"

    def addError(self, test, err):
        # setUpClass errors arrive with a _ErrorHolder whose id names the class
        self.outcomes[test.id()] = "error"

    def addSkip(self, test, reason):
        self.outcomes[test.id()] = "skip"

    def addExpectedFailure(self, test, err):
        self.outcomes[test.id()] = "pass"

    def addUnexpectedSuccess(self, test):
        self.outcomes[test.id()] = "fail"

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.outcomes[test.id()] = "fail"


def run(out, modules):
    sys.path.insert(0, os.getcwd())
    outcomes = {}
    for name in modules:
        try:
            suite = unittest.defaultTestLoader.loadTestsFromName(name)
        except Exception:  # noqa: BLE001 - any import failure is an outcome, not a crash
            outcomes[name] = "import-error"
            continue
        rec = Recorder()
        suite.run(rec)
        failed_import = [t for t in rec.outcomes if t.startswith("unittest.loader._FailedTest")]
        outcomes.update({t: o for t, o in rec.outcomes.items() if t not in failed_import})
        if failed_import:
            outcomes[name] = "import-error"
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(outcomes, fh, indent=1, sort_keys=True)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        sys.exit(2)
    run(sys.argv[1], sys.argv[2:])
