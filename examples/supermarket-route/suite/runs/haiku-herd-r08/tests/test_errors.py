"""C6 and attack bad-input: every entry point (file, argument, record) gives one clear
message and a non-zero exit, never a traceback."""

import os
import tempfile
import unittest

from .support import ROOT, run_cli, write_file

GOOD_PRODUCTS = "PRODUCTS\n1:milk@0,2\n"

SCENARIO_ERRORS = {
    "ragged grid": "GRID\nS..\n...E\n" + GOOD_PRODUCTS + "LIST\n1:milk\n",
    "no S cell": "GRID\n..E\n" + GOOD_PRODUCTS + "LIST\n1:milk\n",
    "two S cells": "GRID\nS.S\n..E\n" + GOOD_PRODUCTS + "LIST\n1:milk\n",
    "unknown character": "GRID\nS.X\n..E\n" + GOOD_PRODUCTS + "LIST\n1:milk\n",
    "no map section": GOOD_PRODUCTS + "LIST\n1:milk\n",
    "text before sections": "hello\nGRID\nS.E\n" + GOOD_PRODUCTS + "LIST\n1:milk\n",
    "product without location": "GRID\nS.E\nPRODUCTS\n1:milk\nLIST\n1:milk\n",
    "product location not row,col": "GRID\nS.E\nPRODUCTS\n1:milk@x\nLIST\n1:milk\n",
    "product outside the grid": "GRID\nS.E\nPRODUCTS\n1:milk@5,5\nLIST\n1:milk\n",
    "same id, different data": "GRID\nS..E\nPRODUCTS\n1:milk@0,1\n1:tea@0,2\nLIST\n1:milk\n",
    "unknown product in list": "GRID\nS.E\n" + GOOD_PRODUCTS + "LIST\n9:bread\n",
    "name differs from the map": "GRID\nS.E\n" + GOOD_PRODUCTS + "LIST\n1:bread\n",
    "product listed twice": "GRID\nS.E\n" + GOOD_PRODUCTS + "LIST\n1:milk, 1:milk\n",
    "empty list": "GRID\nS.E\n" + GOOD_PRODUCTS + "LIST\n\n",
    "requested product unreachable": "GRID\nS#E\nPRODUCTS\n1:milk@0,1\nLIST\n1:milk\n",
    "checkout unreachable": "GRID\nS#E\n" + GOOD_PRODUCTS + "LIST\n1:milk\n",
    "graph edge malformed": "EDGES\nS A\nPRODUCTS\n1:milk@A\nLIST\n1:milk\n",
    "graph weight not positive": "EDGES\nS A 0\nA E 1\nPRODUCTS\n1:milk@A\nLIST\n1:milk\n",
    "graph product on unknown node": "EDGES\nS A 1\nPRODUCTS\n1:milk@Z\nLIST\n1:milk\n",
    "not text": None,
}


class ErrorTests(unittest.TestCase):
    def assert_one_clear_line(self, run):
        self.assertNotEqual(run.returncode, 0)
        self.assertNotIn("Traceback", run.stderr)
        lines = run.stderr.strip().splitlines()
        self.assertEqual(len(lines), 1, run.stderr)
        self.assertTrue(lines[0].startswith("error: "), lines[0])

    def test_scenario_errors_give_one_message_and_no_traceback(self):
        for name, text in SCENARIO_ERRORS.items():
            with self.subTest(case=name):
                if text is None:
                    folder = tempfile.mkdtemp()
                    path = os.path.join(folder, "bin.txt")
                    with open(path, "wb") as handle:
                        handle.write(b"\xff\xfe\x00 not text")
                else:
                    path = write_file(text)
                self.assert_one_clear_line(run_cli(path))

    def test_missing_and_unreadable_files(self):
        self.assert_one_clear_line(run_cli(os.path.join(ROOT, "no-such-scenario.txt")))
        self.assert_one_clear_line(run_cli(tempfile.gettempdir()))  # a folder, not a file

    def test_bad_list_file_and_empty_list_file(self):
        scenario = write_file("GRID\nS.E\n" + GOOD_PRODUCTS)
        self.assert_one_clear_line(run_cli(scenario, "--list", "/no/such/list.txt"))
        self.assert_one_clear_line(run_cli(scenario, "--list", write_file("\n\n", "list.txt")))
        self.assert_one_clear_line(run_cli(scenario, "--list", write_file("9:bread\n", "list.txt")))

    def test_bad_options_exit_non_zero_without_traceback(self):
        scenario = write_file("GRID\nS.E\n" + GOOD_PRODUCTS + "LIST\n1:milk\n")
        for args in (["--walk-speed", "0"], ["--walk-speed", "fast"], ["--pick-seconds", "-1"],
                     ["--delay", "abc"], ["--strategy", "random"]):
            with self.subTest(args=args):
                run = run_cli(scenario, *args)
                self.assertNotEqual(run.returncode, 0)
                self.assertNotIn("Traceback", run.stderr)

    def test_no_output_on_stdout_when_refused(self):
        run = run_cli(write_file("GRID\nS#E\nPRODUCTS\n1:milk@0,1\nLIST\n1:milk\n"))
        self.assertEqual(run.stdout, "")


if __name__ == "__main__":
    unittest.main()
