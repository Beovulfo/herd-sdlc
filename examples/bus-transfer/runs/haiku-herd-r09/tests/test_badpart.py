"""One bad part refuses the whole file, even when it is far from the query."""

import os
import tempfile
import unittest

from tests.helpers import ROOT, cli, run_cli

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "bad_unrelated_route.txt")


class TestBadPart(unittest.TestCase):
    def test_broken_unrelated_route_refuses_the_file(self):
        result = run_cli(FIXTURE, "--from", "A", "--to", "B", "--depart", "08:00")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertEqual(result.stdout, "")
        self.assertIn("line 8", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_broken_trip_at_the_end_refuses_an_answerable_query(self):
        good = "stop A\nstop B\nroute R A B\ntrip R 08:00 08:10\n"
        with tempfile.TemporaryDirectory() as d:
            for extra in ["trip R 08:30 08:20\n", "trip Q 08:00 08:10\n",
                          "trip R 08:00\n", "stop A\n"]:
                path = os.path.join(d, "n.txt")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(good + extra)
                code, out, err = cli(path, "--from", "A", "--to", "B", "--depart", "08:00")
                self.assertEqual(code, 2, (extra, out, err))
                self.assertEqual(out, "")
                self.assertIn("line 5", err)


if __name__ == "__main__":
    unittest.main()
