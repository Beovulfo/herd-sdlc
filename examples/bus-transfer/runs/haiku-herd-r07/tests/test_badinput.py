"""Attack bad-input: every entry point (file, arguments, each record) fails with one clear message."""

import json
import os
import tempfile
import unittest

from tests import support as S

GOOD_ROUTE = {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}
GOOD_QUERY = {"from": "A", "to": "B", "depart": "08:00"}


def doc(**changes):
    base = {"stops": ["A", "B"], "routes": [dict(GOOD_ROUTE)], "query": dict(GOOD_QUERY)}
    for key, value in changes.items():
        if value is None:
            base.pop(key, None)
        else:
            base[key] = value
    return base


def route(**changes):
    r = dict(GOOD_ROUTE)
    for key, value in changes.items():
        if value is None:
            r.pop(key, None)
        else:
            r[key] = value
    return [r]


class TestBadInput(unittest.TestCase):
    def assert_refused(self, code, out, err):
        self.assertIn(code, range(1, 126), f"exit {code}")
        self.assertNotIn("Traceback", err)
        self.assertEqual(out, "")
        lines = err.strip("\n").split("\n")
        self.assertEqual(len(lines), 1, err)
        self.assertTrue(lines[0].startswith(("error:", "no journey:")), err)

    def refuse_doc(self, d):
        code, out, err = S.run_doc(d)
        self.assertEqual(code, 2, f"exit {code}: {err}")
        self.assert_refused(code, out, err)

    def test_missing_file(self):
        self.assert_refused(*S.run_cli(os.path.join(tempfile.gettempdir(), "no-such-network-file.json")))

    def test_unreadable_path_is_a_directory(self):
        self.assert_refused(*S.run_cli(tempfile.gettempdir()))

    def test_no_argument(self):
        import subprocess, sys
        done = subprocess.run([sys.executable, S.PLANNER], capture_output=True, text=True)
        self.assert_refused(done.returncode, done.stdout, done.stderr)

    def test_malformed_json(self):
        folder = tempfile.mkdtemp(prefix="bad-json-")
        path = os.path.join(folder, "n.json")
        with open(path, "w") as handle:
            handle.write("{\"stops\": [")
        self.assert_refused(*S.run_cli(path))

    def test_wrong_top_level_type(self):
        folder = tempfile.mkdtemp(prefix="bad-top-")
        path = os.path.join(folder, "n.json")
        with open(path, "w") as handle:
            json.dump([], handle)
        self.assert_refused(*S.run_cli(path))

    def test_stops_wrong_type_or_empty(self):
        self.refuse_doc(doc(stops=[]))
        self.refuse_doc(doc(stops="A,B"))
        self.refuse_doc(doc(stops=[1, 2]))
        self.refuse_doc(doc(stops=[{"name": "no id"}]))
        self.refuse_doc(doc(stops=[""]))

    def test_routes_wrong_type(self):
        self.refuse_doc(doc(routes="R1"))
        self.refuse_doc(doc(routes=["R1"]))

    def test_route_missing_id_or_stops(self):
        self.refuse_doc(doc(routes=route(id=None)))
        self.refuse_doc(doc(routes=route(stops=None)))
        self.refuse_doc(doc(routes=route(stops=["A"])))

    def test_route_unknown_stop(self):
        self.refuse_doc(doc(routes=route(stops=["A", "Q"])))

    def test_route_trips_and_frequency_together_or_neither(self):
        self.refuse_doc(doc(routes=route(frequency={"first": "08:00", "last": "09:00", "every_min": 10,
                                                    "offsets_min": [0, 5]})))
        self.refuse_doc(doc(routes=route(trips=None)))

    def test_trip_wrong_length(self):
        self.refuse_doc(doc(routes=route(trips=[["08:00"]])))
        self.refuse_doc(doc(routes=route(trips=[["08:00", "08:10", "08:20"]])))

    def test_trips_backwards_in_time(self):
        self.refuse_doc(doc(routes=route(trips=[["08:10", "08:00"]])))

    def test_bad_time_strings(self):
        for bad in ["8am", "08:75", "08-10", "", "25:99", "08:05:99"]:
            self.refuse_doc(doc(routes=route(trips=[[bad, "08:10"]])))
        self.refuse_doc(doc(routes=route(trips=[[800, 810]])))

    def test_frequency_wrong_values(self):
        base = {"first": "08:00", "last": "09:00", "every_min": 10, "offsets_min": [0, 5]}
        self.refuse_doc(doc(routes=route(trips=None, frequency=dict(base, every_min=0))))
        self.refuse_doc(doc(routes=route(trips=None, frequency=dict(base, last="07:00"))))
        self.refuse_doc(doc(routes=route(trips=None, frequency=dict(base, offsets_min=[0]))))
        self.refuse_doc(doc(routes=route(trips=None, frequency=dict(base, offsets_min=[5, 0]))))
        bad = dict(base)
        del bad["first"]
        self.refuse_doc(doc(routes=route(trips=None, frequency=bad)))

    def test_min_transfer_wrong_value(self):
        self.refuse_doc(doc(min_transfer_min=-1))
        self.refuse_doc(doc(min_transfer_min="3"))

    def test_query_missing_keys_or_wrong_type(self):
        self.refuse_doc(doc(query=None))
        self.refuse_doc(doc(query=[]))
        self.refuse_doc(doc(query={"from": "A", "to": "B"}))
        self.refuse_doc(doc(query={"to": "B", "depart": "08:00"}))
        self.refuse_doc(doc(query={"from": "A", "to": "B", "depart": "soon"}))
        self.refuse_doc(doc(query={"from": 1, "to": "B", "depart": "08:00"}))

    def test_unknown_query_stop_is_one_clear_message(self):
        code, out, err = S.run_doc(doc(query={"from": "A", "to": "Z", "depart": "08:00"}))
        self.assertIn(code, (1, 2))
        self.assertNotIn("Traceback", err)
        self.assertEqual(len(err.strip("\n").split("\n")), 1)
        self.assertIn("Z", err)

    def test_missing_stops_key(self):
        self.refuse_doc(doc(stops=None))


if __name__ == "__main__":
    unittest.main()
