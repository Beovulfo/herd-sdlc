"""C4: any network shape, any timetable (loops, overtaking trips, dwell, past midnight,
duplicate names, disconnected parts, empty route list, one stop) matches the oracle."""

import random
import unittest

from busplan.feed import feed_from_data
from busplan.planner import plan
from tests.support import SHAPES, as_dict, check_legs, make_feed, oracle, queries


class EveryShape(unittest.TestCase):
    def test_each_shape_matches_the_oracle(self):
        for shape in SHAPES:
            for seed in range(6):
                rng = random.Random(f"shape-{shape}-{seed}")
                feed = make_feed(rng, shape)
                parsed = feed_from_data(feed)
                for start, dest, depart, mc in queries(rng, feed, 12):
                    with self.subTest(shape=shape, seed=seed, start=start, dest=dest,
                                      depart=depart, mc=mc):
                        j = plan(parsed, start, dest, depart, mc)
                        self.assertEqual(None if j is None else j.arrival,
                                         oracle(feed, start, dest, depart, mc))
                        if j is not None:
                            check_legs(self, feed, start, dest, depart, mc, as_dict(j))


class PastMidnight(unittest.TestCase):
    def test_times_after_24_hundred_are_one_service_day(self):
        feed = {"stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Beta"}],
                "routes": [{"id": "N1", "stops": ["A", "B"], "trips": [["24:50", "25:10"]]}]}
        j = plan(feed_from_data(feed), "A", "B", 24 * 3600 + 30 * 60, 180)
        self.assertIsNotNone(j)
        self.assertEqual(j.arrival, 25 * 3600 + 10 * 60)

    def test_no_wrap_to_the_next_day(self):
        feed = {"stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Beta"}],
                "routes": [{"id": "N1", "stops": ["A", "B"], "trips": [["00:30", "00:40"]]}]}
        self.assertIsNone(plan(feed_from_data(feed), "A", "B", 23 * 3600, 180))


if __name__ == "__main__":
    unittest.main()
