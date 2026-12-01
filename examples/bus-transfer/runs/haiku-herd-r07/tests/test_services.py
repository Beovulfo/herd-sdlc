"""C5: several trips per route, frequency timetables, overtaking trips, times past 24:00."""

import unittest

from tests import support as S


class TestServices(unittest.TestCase):
    def test_overtaking_trip_is_used(self):
        # The second trip leaves later but arrives first: the planner must take it.
        d = {
            "stops": ["A", "B"],
            "routes": [{"id": "R1", "stops": ["A", "B"],
                        "trips": [["08:00", "08:50"], ["08:10", "08:20"]]}],
            "query": {"from": "A", "to": "B", "depart": "08:00"},
        }
        code, out, err = S.run_doc(d)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "depart 08:00 from A\nboard R1 at A 08:10\nalight R1 at B 08:20\narrive B 08:20\n")

    def test_frequency_timetable(self):
        # Buses leave A at 08:00, 08:15, 08:30 and so on until 09:00.
        d = {
            "stops": ["A", "B", "C"],
            "routes": [
                {"id": "F1", "stops": ["A", "B", "C"],
                 "frequency": {"first": "08:00", "last": "09:00", "every_min": 15,
                               "offsets_min": [0, 5, 12]}},
            ],
            "query": {"from": "A", "to": "C", "depart": "08:01"},
        }
        code, out, err = S.run_doc(d)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "depart 08:01 from A\nboard F1 at A 08:15\nalight F1 at C 08:27\narrive C 08:27\n")

    def test_times_past_midnight(self):
        d = {
            "stops": ["A", "B", "C"],
            "routes": [
                {"id": "N1", "stops": ["A", "B"], "trips": [["24:30", "24:40"]]},
                {"id": "N2", "stops": ["B", "C"], "trips": [["25:43", "25:55"]]},
            ],
            "query": {"from": "A", "to": "C", "depart": "24:00"},
        }
        code, out, err = S.run_doc(d)
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out,
            "depart 24:00 from A\nboard N1 at A 24:30\nalight N1 at B 24:40\n"
            "board N2 at B 25:43\nalight N2 at C 25:55\narrive C 25:55\n",
        )

    def test_many_trips_match_oracle(self):
        import random
        rng = random.Random(21)
        for shape in ("line", "random", "dense"):
            for _ in range(15):
                model = S.gen_model(rng, shape, n_stops=9, n_routes=8, trips_per_route=6,
                                    frequency_share=0.4)
                routes = S.expand(model)
                src, dst = rng.sample(model["stops"], 2)
                depart = rng.randrange(0, 1500)
                expected = S.oracle(routes, src, dst, depart, 3)
                code, out, err = S.run_doc(S.to_doc(rng, model, src, dst, depart, readable=True))
                if expected is None:
                    self.assertEqual(code, 1, out)
                else:
                    self.assertEqual(code, 0, err)
                    self.assertEqual(S.check_output(out, routes, src, dst, depart, 3), expected)


if __name__ == "__main__":
    unittest.main()
