"""C1: earliest arrival equals an independent brute-force search, and every printed leg is valid."""

import random
import unittest

from tests.support import brute, date_of, planner_query, random_model, random_query, recount


class TestReference(unittest.TestCase):
    def test_300_seeded_random_networks_match_brute_force(self):
        journeys = 0
        for seed in range(300):
            rng = random.Random(seed)
            m = random_model(rng, n_stops=rng.randint(2, 7), n_trips=rng.randint(1, 9),
                             loops=rng.random() < 0.5, twins=rng.random() < 0.3)
            src, dst, depart, date = random_query(rng, m)
            want = brute(m, src, dst, depart, date_of(date))
            got = planner_query(m, src, dst, depart, date)
            if want is None:
                self.assertIsNone(got, f"seed {seed}: planner found a journey brute force did not")
                continue
            self.assertIsNotNone(got, f"seed {seed}: planner found no journey, brute force arrives {want}")
            arrive = recount(got, m, src, dst, depart, date)
            self.assertEqual(arrive, want, f"seed {seed}: arrival {arrive} != brute force {want}")
            journeys += 1
        self.assertGreater(journeys, 100, "too few journeys tested to mean anything")


if __name__ == "__main__":
    unittest.main()
