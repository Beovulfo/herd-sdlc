"""Attack other-reading: every reading of stops, times, skipped stops and empty routes is served."""
import copy
import json
import os
import shutil
import tempfile
import unittest

from tests.test_support import cli_on, run_cli

TIGHT = {
    "stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"},
              {"id": "C", "name": "Charlie"}, {"id": "D", "name": "Delta"}],
    "routes": [
        {"id": "R1", "stops": ["A", "B"], "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]},
        {"id": "R2", "stops": ["B", "C"], "trips": [
            {"id": "u1", "times": ["08:12", "08:30"]},
            {"id": "u2", "times": ["08:13", "08:35"]}]},
        {"id": "R3", "stops": ["A", "C"], "trips": [{"id": "s1", "times": ["08:05", "09:00"]}]},
        {"id": "R4", "stops": ["D"], "trips": []},
    ]}

TIGHT_OUT = ["Depart A at 08:00",
             "Take R1 from A at 08:00 to B at 08:10",
             "Change at B (wait 3 min)",
             "Take R2 from B at 08:13 to C at 08:35",
             "Arrive C at 08:35"]

SKIPS_AND_LATE = {
    "stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"}, {"id": "C", "name": "Charlie"}],
    "routes": [
        {"id": "N1", "stops": ["A", "B", "C"], "trips": [
            {"id": "n1", "times": ["25:30", None, "25:50"]}]},
    ]}


class Readings(unittest.TestCase):
    def test_tight_change_case(self):
        proc = cli_on(TIGHT, ["A", "C", "08:00"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), TIGHT_OUT)

    def test_stops_by_id_and_by_name_are_the_same(self):
        by_id = cli_on(TIGHT, ["A", "C", "08:00"]).stdout
        by_name = cli_on(TIGHT, ["Alpha", "Charlie", "08:00"]).stdout
        self.assertEqual(by_id, by_name)

    def test_times_with_and_without_leading_zero_and_seconds(self):
        outs = {cli_on(TIGHT, ["A", "C", t]).stdout for t in ["8:00", "08:00", "08:00:00"]}
        self.assertEqual(len(outs), 1)

    def test_past_midnight_departure_is_same_service_day(self):
        proc = cli_on(SKIPS_AND_LATE, ["A", "C", "25:30"], json_out=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout)
        self.assertEqual(got["departure"], "25:30")
        self.assertEqual(got["arrival"], "25:50")

    def test_skipped_stop_and_route_without_trips(self):
        raw = copy.deepcopy(TIGHT)
        proc = cli_on(raw, ["A", "D", "08:00"])
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        proc = cli_on(SKIPS_AND_LATE, ["B", "C", "25:00"])
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)

    def test_file_argument_path_with_spaces(self):
        folder = tempfile.mkdtemp(prefix="planner read ")
        try:
            path = os.path.join(folder, "my network.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(TIGHT, handle)
            proc = run_cli([path, "A", "C", "08:00"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
        finally:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
