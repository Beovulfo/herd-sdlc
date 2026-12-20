"""evals/real_user.json `tests` and evals/real_user.py: every listed unit test exists, and the runner reports a case's
tests as pass or FAIL. The listed tests themselves run in the main suite, so they are not run again here."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from evals import real_user


class Listed(unittest.TestCase):
    def test_every_listed_test_exists(self):
        self.assertEqual(real_user.missing_tests(real_user.load_cases()), [])

    def test_a_missing_or_renamed_test_is_named(self):
        cases = [{"id": "U99", "tests": ["tests.test_init_first.NoSuchClass", "tests.no_such_module",
                                         "tests.test_init_first"]}]
        self.assertEqual(real_user.missing_tests(cases),
                         ["U99: tests.test_init_first.NoSuchClass", "U99: tests.no_such_module"])

    def test_every_case_has_a_tests_list(self):
        for case in real_user.load_cases():
            self.assertIsInstance(case.get("tests"), list, case["id"])


class Runner(unittest.TestCase):
    def run_main(self, cases):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "cases.json")
            path.write_text(json.dumps(cases))
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(real_user, "CASES", path), mock.patch.object(
                    real_user, "load_cases", lambda p=path: json.loads(p.read_text())), redirect_stdout(out), \
                    redirect_stderr(err):
                code = real_user.main([])
        return code, out.getvalue(), err.getvalue()

    def test_pass_fail_and_untested_cases(self):
        cases = [{"id": "U1", "status": "s", "tests": ["evals.test_real_user.Listed.test_every_case_has_a_tests_list"]},
                 {"id": "U2", "status": "s", "tests": []}]
        code, out, _ = self.run_main(cases)
        self.assertEqual(code, 0)
        self.assertIn("1 of 1 pass", out)
        self.assertIn("| U2 | s | none | n/a |", out)
        with mock.patch.object(real_user, "run_case", return_value=(False, "FAILED (failures=1)")):
            code, out, _ = self.run_main(cases)
        self.assertEqual(code, 1)
        self.assertIn("FAIL (FAILED (failures=1))", out)

    def test_an_unknown_test_is_refused_before_anything_runs(self):
        with mock.patch.object(real_user, "run_case") as run:
            code, _, err = self.run_main([{"id": "U1", "status": "s", "tests": ["tests.no_such_module"]}])
        self.assertEqual(code, 2)
        self.assertIn("U1: tests.no_such_module", err)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
