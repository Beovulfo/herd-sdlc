"""Regression and hidden-acceptance coverage (0.24.3): a test that newly fails blocks done even when the baseline
never saw it (#416), and hidden acceptance tests listed with --acceptance-ids must show they passed (#415)."""
import json
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd, herd_regression, herd_supervise

PY = shlex.quote(sys.executable)


class NewFailures(unittest.TestCase):
    """#416: compare() blocks a failure absent from the baseline or skipped there; old failures stay allowed."""

    def compare(self, base, now):
        record = {"status": "recorded", "spec": {}, "tests": base}
        with mock.patch.object(herd_regression, "run", return_value={"status": "recorded", "tests": now}):
            return herd_regression.compare(".", record)[0]

    def test_a_test_collected_only_now_that_fails(self):
        self.assertEqual(self.compare({"a": "passed"}, {"a": "passed", "b": "failed"}),
                         ["test newly failing: b (not in the baseline)"])

    def test_skipped_at_init_then_failing(self):
        self.assertEqual(self.compare({"a": "skipped"}, {"a": "failed"}), ["test newly failing: a (skipped at init)"])

    def test_an_old_failure_does_not_block(self):
        self.assertEqual(self.compare({"a": "failed", "b": "passed"}, {"a": "failed", "b": "passed"}), [])

    def test_a_recovered_test_and_a_new_passing_one(self):
        self.assertEqual(self.compare({"a": "failed"}, {"a": "passed", "c": "passed"}), [])

    def test_a_lost_pass_still_blocks(self):
        self.assertEqual(self.compare({"a": "passed"}, {"a": "failed"}), ["existing test regressed: a (failed)"])


HIDDEN = "import unittest\nclass H(unittest.TestCase):\n    def test_h(self):\n        self.assert{}\n"
PUBLIC = "import unittest\nclass P(unittest.TestCase):\n    def test_p(self):\n        pass\n"
# writes the hidden test's result to the report Herd names, as a JSON map of test id to passed, failed or skipped
REPORTER = (PY + " -c \"import json,os,unittest; r=unittest.TestResult(); unittest.defaultTestLoader.loadTestsFromName("
            "'hidden').run(r); open(os.environ['HERD_ACCEPTANCE_REPORT'],'w').write(json.dumps({'hidden.H.test_h': "
            "'failed' if r.failures or r.errors else 'passed'}))\"")


class Acceptance(unittest.TestCase):
    """#415: with required ids, a run that never ran (or failed) a hidden test is not passed acceptance."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.adir = Path(tmp.name) / "repo", Path(tmp.name) / "acc"
        self.root.mkdir()
        self.adir.mkdir()
        (self.root / "test_public.py").write_text(PUBLIC)

    def accept(self, cmd, hidden_passes, ids=("hidden.H.test_h",)):
        (self.adir / "hidden.py").write_text(HIDDEN.format("True(True)" if hidden_passes else "True(False)"))
        acc = herd_supervise.accept(self.root, self.adir, cmd, ids=list(ids) if ids else None,
                                    zero_tests=herd.ran_zero_tests)
        return acc, herd_supervise.accept_problem(acc)

    def test_public_only_green_without_a_report_is_refused(self):
        acc, problem = self.accept(f"{PY} -m unittest discover", hidden_passes=False)
        self.assertFalse(acc["passed"])
        self.assertIn("hidden.H.test_h", problem)
        self.assertIn("wrote no per-test report", problem)

    def test_failing_hidden_is_refused(self):
        acc, problem = self.accept(REPORTER, hidden_passes=False)
        self.assertFalse(acc["passed"])
        self.assertEqual(acc["missing"], ["hidden.H.test_h"])

    def test_passing_hidden_is_accepted(self):
        acc, problem = self.accept(REPORTER, hidden_passes=True)
        self.assertTrue(acc["passed"], acc)
        self.assertIsNone(problem)
        self.assertEqual(acc["coverage"], "1 of 1 required hidden tests passed")

    def test_without_ids_the_report_says_coverage_is_not_checked(self):
        acc, problem = self.accept(f"{PY} -m unittest discover", hidden_passes=False, ids=None)
        self.assertTrue(acc["passed"])  # generic commands keep working, honestly labelled
        self.assertIn("not checked", acc["coverage"])

    def test_a_run_of_zero_tests_is_refused(self):
        acc, problem = self.accept(f"{PY} -c \"print('Ran 0 tests in 0.000s'); print('OK')\"", True, ids=None)
        self.assertFalse(acc["passed"])
        self.assertIn("ran zero tests", problem)

    def test_ids_file(self):
        f = Path(self.adir.parent) / "ids.txt"
        f.write_text("# required\nhidden.H.test_h\n\nhidden.py::H::test_other  # pytest form\n")
        self.assertEqual(herd_supervise.read_ids(f), ["hidden.H.test_h", "hidden.py::H::test_other"])
        self.assertEqual(herd_supervise._norm("hidden.py::H::test_other"), "hidden.H.test_other")
        f.write_text("# none\n")
        with self.assertRaises(ValueError):
            herd_supervise.read_ids(f)

    def test_junit_report_ids_match(self):
        report = Path(self.adir.parent) / "r.xml"
        report.write_text('<testsuite tests="1"><testcase classname="hidden.H" name="test_h"/></testsuite>')
        self.assertEqual(herd_supervise._required(report, ["hidden.py::H::test_h"])[0], [])
        report.write_text(json.dumps({"hidden.H.test_h": "skipped"}))
        self.assertEqual(herd_supervise._required(report, ["hidden.H.test_h"])[0], ["hidden.H.test_h"])


if __name__ == "__main__":
    unittest.main()
