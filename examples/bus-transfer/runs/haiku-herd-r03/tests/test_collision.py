"""Two entries that share a name both count; contradictory identities are refused."""

import unittest

from busplanner import NetworkError, QueryError, Timetable, plan
from tests.helpers import run_cli, write_json
import tempfile, os

SAME_NAME = {
    "stops": [{"id": "X1", "name": "Central"}, {"id": "X2", "name": "Central"},
              {"id": "Y", "name": "Yard"}],
    "routes": [{"id": "R", "stops": ["X2", "Y"],
                "trips": [{"id": "T", "times": ["08:00", "08:10"]}]}],
}


class TestCollision(unittest.TestCase):
    def test_both_same_name_stops_are_counted(self):
        timetable = Timetable(SAME_NAME)
        self.assertEqual(len(timetable.stop_ids), 3)

    def test_ambiguous_name_is_refused_but_id_works(self):
        with self.assertRaises(QueryError) as raised:
            plan(SAME_NAME, "Central", "Yard", "07:00")
        self.assertIn("ambiguous", str(raised.exception))
        journey = plan(SAME_NAME, "X2", "Y", "07:00")
        self.assertTrue(journey.found)

    def test_same_stop_id_with_different_data_is_refused(self):
        data = {"stops": [{"id": "A", "name": "One"}, {"id": "A", "name": "Two"}],
                "routes": []}
        with self.assertRaises(NetworkError):
            Timetable(data)

    def test_duplicate_route_and_trip_ids_are_refused(self):
        route = {"id": "R", "stops": ["A", "B"],
                 "trips": [{"id": "T", "times": ["08:00", "08:10"]}]}
        stops = [{"id": "A"}, {"id": "B"}]
        with self.assertRaises(NetworkError):
            Timetable({"stops": stops, "routes": [route, dict(route)]})
        other = {"id": "R2", "stops": ["A", "B"],
                 "trips": [{"id": "T", "times": ["09:00", "09:10"]}]}
        with self.assertRaises(NetworkError):
            Timetable({"stops": stops, "routes": [route, other]})

    def test_cli_refuses_duplicate_ids_with_exit_one(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            write_json(path, {"stops": [{"id": "A", "name": "X"}, {"id": "A", "name": "Y"}],
                              "routes": []})
            result = run_cli(path, "A", "A", "08:00")
            self.assertEqual(result.returncode, 1)
            self.assertIn("duplicate", result.stderr)
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
