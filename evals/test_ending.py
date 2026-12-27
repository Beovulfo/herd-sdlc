"""How a run ended (Run.error, Run.ended) and what a failed run's detail says about it."""
import json
import tempfile
import unittest
from pathlib import Path

from evals import run as runner
from evals.runs import Run

API = {"type": "result", "subtype": "success", "is_error": True, "terminal_reason": "api_error",
       "result": "API Error: the response exceeded\nthe output maximum"}
BUDGET = {"type": "result", "subtype": "error_max_budget_usd", "is_error": False}
NORMAL = {"type": "result", "subtype": "success", "is_error": False, "terminal_reason": "completed", "result": "Done."}


class TestEnding(unittest.TestCase):
    def run_with(self, result):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        log = Path(tmp.name) / "run-1.jsonl"
        log.write_text(json.dumps(result) + "\n" if result else "")
        return Run(log)

    def test_each_ending(self):
        for result, ended, error in (
                (API, "error", "api_error: API Error: the response exceeded the output maximum"),
                (BUDGET, "error", "error_max_budget_usd"),
                ({"type": "result", "is_error": True, "result": None}, "error", "error"),
                (NORMAL, "model", None),
                ({"type": "result", "subtype": 3, "is_error": "yes"}, "model", None),
                (None, "cut off", None)):
            with self.subTest(result=result):
                run = self.run_with(result)
                self.assertEqual((run.ended, run.error), (ended, error))

    def test_a_long_error_is_cut(self):
        self.assertLess(len(self.run_with({**API, "result": "x" * 5000}).error), 250)

    def test_a_failed_row_names_the_ending_and_keeps_the_scorers_words(self):
        row = runner.leg_row(1, self.run_with(API), False, "no red", True)
        self.assertTrue(row["detail"].startswith("no red (the run ended on an error, not by the model: api_error"))
        self.assertEqual(row["ended"], "error")
        self.assertEqual(runner.leg_row(1, self.run_with(NORMAL), False, "no red", True)["detail"],
                         "no red (the model ended its turn)")

    def test_a_passed_row_keeps_its_detail_but_records_the_error(self):
        row = runner.leg_row(1, self.run_with(API), True, "ok", True)
        self.assertEqual((row["passed"], row["detail"], row["ended"]), (True, "ok", "error"))

    def test_a_timed_out_row_is_cut_off_even_with_a_result(self):
        row = runner.leg_row(1, self.run_with(NORMAL), False, "timed out", False)
        self.assertEqual((row["detail"], row["ended"]), ("timed out", "cut off"))


if __name__ == "__main__":
    unittest.main()
