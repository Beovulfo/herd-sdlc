"""Offline checks for SWE-bench evidence. No model or repository snapshots required."""
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from evals import ce, metrics, suite


def load_verifier():
    folder = Path(__file__).resolve().parents[1] / "examples" / "swe-verified"
    spec = importlib.util.spec_from_file_location("swe_verify", folder / "swe_verify.py")
    mod = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(folder), *sys.path]), patch.dict(sys.modules):
        sys.modules.pop("prefetch", None)
        spec.loader.exec_module(mod)
    return mod


class Evidence(unittest.TestCase):
    def test_identical_zero_scores_have_distinct_evidence(self):
        verifier = load_verifier()
        line = "case resolved=no FAIL_TO_PASS 0/1 PASS_TO_PASS 0/1"
        for code, timeout, counts, n, expected in (
                (1, False, [2, 0], 2, "reported"), (1, False, [2, 0], 1, "partial_report"),
                (2, False, [0, 1], 0, "collection_error"), (5, False, [0, 0], 0, "no_tests"),
                (-9, True, None, 0, "timeout"), (1, False, None, 0, "missing_or_empty_report"),
                (3, False, None, 0, "pytest_error"), (1, False, None, 2, "partial_report")):
            with self.subTest(expected=expected), contextlib.redirect_stderr(io.StringIO()) as err:
                verifier.emit_diagnostics(code, timeout, dict.fromkeys(range(n), "failed"), counts)
                row = suite.swe_result(subprocess.CompletedProcess([], 0, line, err.getvalue()))
                self.assertFalse(row["passed"])
                self.assertEqual(row["verifier"]["status"], expected)
                self.assertEqual(row["verifier"]["failed"], n)
                self.assertEqual(row["verifier"]["exit"], code)

    def test_refusal_and_bad_diagnostics(self):
        proc = subprocess.CompletedProcess([], 2, "case resolved=yes", "private text")
        self.assertNotIn("private", json.dumps(suite.swe_result(proc)))
        self.assertFalse(suite.swe_result(proc)["passed"])
        proc.returncode, proc.stderr = 0, "SWE_DIAG invalid"
        self.assertTrue(suite.swe_result(proc)["passed"])
        self.assertEqual(suite.swe_result(proc)["verifier"]["status"], "missing_diagnostics")

    def test_unknowns_still_count(self):
        rows = [metrics.normalise(dict(task="swe-verified", instance=str(i), herd_done=True,
                                       passed=False)) for i in range(3)]
        self.assertEqual(ce.swe_evidence(rows), "")
        rows[0]["verifier"] = {"status": "reported"}
        rows[1]["verifier"] = {"status": "timeout"}
        text = ce.swe_evidence(rows)
        self.assertIn("2/3 runs (2 accepted)", text)
        self.assertIn("1 of 1 accepted", text)
        self.assertIn("unknown=1", text)
