"""C1: the journey found arrives earliest. Compared with an independent oracle."""

import random
import unittest

from busplan.feed import feed_from_data, parse_time, format_time
from busplan.planner import plan
from tests.support import HAND_FEED, SHAPES, make_feed, oracle, queries


class HandCase(unittest.TestCase):
    def test_hand_case_arrives_at_0840_with_one_change(self):
        feed = feed_from_data(HAND_FEED)
        j = plan(feed, "A", "D", parse_time("08:00"), 180)
        self.assertEqual(format_time(j.arrival), "08:40:00")
        self.assertEqual([(leg.route, leg.board, leg.alight) for leg in j.legs],
                         [("R1", "A", "B"), ("R2", "B", "D")])


class RandomAgainstOracle(unittest.TestCase):
    def test_300_random_networks_arrive_as_early_as_the_oracle(self):
        checked = 0
        for seed in range(300):
            shape = SHAPES[seed % len(SHAPES)]
            rng = random.Random(f"earliest-{seed}")
            feed = make_feed(rng, shape)
            parsed = feed_from_data(feed)
            for start, dest, depart, mc in queries(rng, feed, 4):
                with self.subTest(seed=seed, shape=shape, start=start, dest=dest,
                                  depart=depart, mc=mc):
                    j = plan(parsed, start, dest, depart, mc)
                    want = oracle(feed, start, dest, depart, mc)
                    self.assertEqual(None if j is None else j.arrival, want)
                    checked += 1
        self.assertGreater(checked, 1000)

    def test_dense_networks_with_many_changes_arrive_as_early_as_the_oracle(self):
        """Many routes over few stops, so most journeys change buses at least once."""
        multi = 0
        for seed in range(150):
            rng = random.Random(f"dense-{seed}")
            n = rng.randint(4, 6)
            ids = [f"D{i}" for i in range(n)]
            routes = []
            for r in range(rng.randint(6, 10)):
                seq = rng.sample(ids, rng.randint(2, 4))
                trips = []
                for _ in range(rng.randint(2, 5)):
                    t = rng.randint(6 * 60, 9 * 60)
                    entries = []
                    for pos in range(len(seq)):
                        if pos:
                            t += rng.randint(3, 15)
                        entries.append(f"{t // 60:02d}:{t % 60:02d}")
                        t += rng.choice((0, 0, 1))
                    trips.append(entries)
                routes.append({"id": f"R{r}", "stops": seq, "trips": trips})
            feed = {"stops": [{"id": i, "name": i} for i in ids], "routes": routes}
            parsed = feed_from_data(feed)
            for start, dest, depart, mc in queries(rng, feed, 6):
                with self.subTest(seed=seed, start=start, dest=dest, depart=depart, mc=mc):
                    j = plan(parsed, start, dest, depart, mc)
                    self.assertEqual(None if j is None else j.arrival,
                                     oracle(feed, start, dest, depart, mc))
                    if j is not None and len(j.legs) > 1:
                        multi += 1
        self.assertGreater(multi, 40)


if __name__ == "__main__":
    unittest.main()
