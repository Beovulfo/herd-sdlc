"""Attack collision: shared names, values and positions are all counted; contradictions are refused."""
import json
import os
import unittest

from tests.test_support import FIXTURES, cli_on, load_planner, run_cli

# Two different stops both called "Central"; both are served.
SAME_NAME = {"stops": [{"id": "C1", "name": "Central"}, {"id": "C2", "name": "Central"},
                       {"id": "B", "name": "Bravo"}],
             "routes": [
                 {"id": "R1", "stops": ["C1", "B"], "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]},
                 {"id": "R2", "stops": ["C2", "B"], "trips": [{"id": "t2", "times": ["09:00", "09:12"]}]},
             ]}

# Two parallel trips with identical times, plus a loop route visiting A twice.
PARALLEL = {"stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"}, {"id": "C", "name": "Charlie"}],
            "routes": [
                {"id": "R1", "stops": ["A", "B"], "trips": [
                    {"id": "t1", "times": ["08:00", "08:10"]},
                    {"id": "t2", "times": ["08:00", "08:10"]}]},
                {"id": "L", "stops": ["A", "B", "A", "C"], "trips": [
                    {"id": "l1", "times": ["07:00", "07:10", "07:20", "07:40"]}]},
            ]}


class Collisions(unittest.TestCase):
    def test_same_name_stops_both_served_by_id(self):
        proc = cli_on(SAME_NAME, ["C2", "B", "08:30"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Take R2 from C2 at 09:00 to B at 09:12", proc.stdout.splitlines())
        proc = cli_on(SAME_NAME, ["C1", "B", "07:30"])
        self.assertIn("Take R1 from C1 at 08:00 to B at 08:10", proc.stdout.splitlines())

    def test_shared_name_is_refused_as_ambiguous(self):
        proc = cli_on(SAME_NAME, ["Central", "B", "08:30"])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Central", proc.stderr)
        self.assertIn("ambiguous", proc.stderr)
        self.assertEqual(len(proc.stderr.strip().splitlines()), 1)

    def test_parallel_trips_with_same_times_are_both_loaded(self):
        planner = load_planner()
        raw_net = planner.build_network(PARALLEL)
        trips = {(rid, tid) for rid, tid, _, _ in raw_net["trips"]}
        self.assertEqual(trips, {("R1", "t1"), ("R1", "t2"), ("L", "l1")})
        self.assertEqual(len(planner.connections(raw_net)), 1 + 1 + 3)
        proc = cli_on(PARALLEL, ["A", "B", "08:00"], json_out=True)
        got = json.loads(proc.stdout)
        self.assertEqual(got["arrival"], "08:10")
        self.assertEqual(got["legs"][0]["route"], "R1")
        self.assertIn(got["legs"][0]["trip"], ("t1", "t2"))

    def test_loop_route_visiting_a_stop_twice_is_valid(self):
        proc = cli_on(PARALLEL, ["B", "C", "07:00"], json_out=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout)
        self.assertEqual(got["arrival"], "07:40")
        self.assertEqual(len(got["legs"]), 1)

    def test_contradictory_stop_id_fixture_refused(self):
        proc = run_cli([os.path.join(FIXTURES, "contradict.json"), "A", "B", "08:00"])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(len(proc.stderr.strip().splitlines()), 1)
        self.assertNotIn("Traceback", proc.stderr)


if __name__ == "__main__":
    unittest.main()
