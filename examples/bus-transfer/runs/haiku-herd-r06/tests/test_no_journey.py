"""C6: when no journey is possible, say so clearly (exit 1, 'no journey possible' on stderr)."""

import random
import unittest

from busplan.feed import feed_from_data
from busplan.planner import plan
from tests.support import SHAPES, make_feed, oracle, queries, run_cli_feed

NO_LINK = {"stops": [{"id": s, "name": s} for s in "ABCD"],
           "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}]}
TIGHT = {"stops": [{"id": s, "name": s} for s in "ABC"],
         "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
                    {"id": "R2", "stops": ["B", "C"], "trips": [["08:12", "08:20"]]}]}
ONE_WAY = {"stops": [{"id": s, "name": s} for s in "AB"],
           "routes": [{"id": "R1", "stops": ["B", "A"], "trips": [["08:00", "08:10"]]}]}


class Refusals(unittest.TestCase):
    def assertNoJourney(self, feed, args):
        code, out, err = run_cli_feed(feed, args)
        self.assertEqual(code, 1, err)
        self.assertEqual(out, "")
        self.assertIn("no journey possible", err)
        self.assertNotIn("Traceback", err)

    def test_disconnected_stops(self):
        self.assertNoJourney(NO_LINK, ["--from", "C", "--to", "D", "--depart", "08:00"])

    def test_too_late(self):
        self.assertNoJourney(NO_LINK, ["--from", "A", "--to", "B", "--depart", "08:01"])

    def test_change_too_tight(self):
        self.assertNoJourney(TIGHT, ["--from", "A", "--to", "C", "--depart", "08:00"])

    def test_only_reachable_in_the_other_direction(self):
        self.assertNoJourney(ONE_WAY, ["--from", "A", "--to", "B", "--depart", "08:00"])

    def test_unknown_stop_is_bad_input_not_no_journey(self):
        code, out, err = run_cli_feed(NO_LINK, ["--from", "Q", "--to", "B", "--depart", "08:00"])
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("error:"))

    def test_tight_change_works_with_a_shorter_change_time(self):
        code, out, err = run_cli_feed(TIGHT, ["--from", "A", "--to", "C", "--depart", "08:00",
                                              "--min-change", "1"])
        self.assertEqual(code, 0, err)


class ReachabilityOnRandomNetworks(unittest.TestCase):
    def test_no_journey_exactly_when_nothing_reaches_the_destination(self):
        for seed in range(200):
            shape = SHAPES[seed % len(SHAPES)]
            rng = random.Random(f"reach-{seed}")
            feed = make_feed(rng, shape)
            parsed = feed_from_data(feed)
            for start, dest, depart, mc in queries(rng, feed, 4):
                with self.subTest(seed=seed, shape=shape, start=start, dest=dest):
                    j = plan(parsed, start, dest, depart, mc)
                    self.assertEqual(j is None, oracle(feed, start, dest, depart, mc) is None)


if __name__ == "__main__":
    unittest.main()
