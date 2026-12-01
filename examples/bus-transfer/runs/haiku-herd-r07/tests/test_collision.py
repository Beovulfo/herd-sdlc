"""Attack collision: distinct entries that share a name, value or position are each counted.
Input that contradicts itself (one id with different data) is refused."""

import os
import unittest

from tests import support as S
from planner import build_network  # counting check only: the number of runs and stops

ROOT = S.ROOT


class TestCollision(unittest.TestCase):
    def test_same_route_id_with_different_data_is_refused(self):
        path = os.path.join(ROOT, "tests", "fixtures", "dup_route.json")
        code, out, err = S.run_cli(path)
        self.assertEqual(code, 2, err)
        self.assertIn("given twice with different data", err)
        self.assertNotIn("Traceback", err)

    def test_same_stop_id_with_different_data_is_refused(self):
        doc = {
            "stops": [{"id": "A", "name": "Main"}, {"id": "A", "name": "Other"}],
            "routes": [], "query": {"from": "A", "to": "A", "depart": "08:00"},
        }
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 2, err)
        self.assertNotIn("Traceback", err)

    def test_stops_sharing_a_display_name_are_both_counted(self):
        doc = {
            "stops": [{"id": "A1", "name": "Central"}, {"id": "A2", "name": "Central"},
                      {"id": "B", "name": "Harbour"}],
            "routes": [
                {"id": "R1", "stops": ["A1", "B"], "trips": [["08:00", "08:10"]]},
                {"id": "R2", "stops": ["A2", "B"], "trips": [["09:00", "09:10"]]},
            ],
            "query": {"from": "A2", "to": "B", "depart": "08:30"},
        }
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "depart 08:30 from A2\nboard R2 at A2 09:00\nalight R2 at B 09:10\narrive B 09:10\n")

    def test_routes_with_identical_stops_and_times_are_both_counted(self):
        route_a = {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}
        route_b = {"id": "R2", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}
        doc = {"stops": ["A", "B"], "routes": [route_a, route_b],
               "query": {"from": "A", "to": "B", "depart": "07:59"}}
        network = build_network(doc)
        self.assertEqual(len(network.trip_route), 2)
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 0, err)
        self.assertIn("arrive B 08:10", out)

    def test_identical_trips_on_one_route_are_both_counted(self):
        doc = {"stops": ["A", "B"],
               "routes": [{"id": "R1", "stops": ["A", "B"],
                           "trips": [["08:00", "08:10"], ["08:00", "08:10"]]}],
               "query": {"from": "A", "to": "B", "depart": "07:59"}}
        self.assertEqual(len(build_network(doc).trip_route), 2)

    def test_identical_repeat_of_a_route_is_accepted(self):
        route_a = {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}
        doc = {"stops": ["A", "B"], "routes": [route_a, dict(route_a)],
               "query": {"from": "A", "to": "B", "depart": "07:59"}}
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main()
