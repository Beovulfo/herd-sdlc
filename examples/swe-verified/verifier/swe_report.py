"""pytest plugin for swe_verify.py: writes one outcome per test node id to $SWE_REPORT as JSON.

Outcomes: passed, failed, skipped, xfailed, xpassed. Setup or teardown errors count as failed, and a failure
of a node id is kept even when a later phase passes.
"""
import json
import os

RESULTS = {}


def _outcome(report):
    if report.failed:
        return "failed"
    if report.skipped:
        return "xfailed" if hasattr(report, "wasxfail") else "skipped"
    if report.when == "call":
        return "xpassed" if hasattr(report, "wasxfail") else "passed"
    return None


def pytest_runtest_logreport(report):
    out = _outcome(report)
    if out is not None and RESULTS.get(report.nodeid) != "failed":
        RESULTS[report.nodeid] = out


def pytest_sessionfinish(session):
    with open(os.environ["SWE_REPORT"], "w", encoding="utf-8") as fh:
        json.dump(RESULTS, fh)
