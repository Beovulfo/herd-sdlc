"""Refusal attack: the planner refuses (exit 3) only when a plain search finds no journey,
and never refuses a valid feed."""
import unittest

from tests import _gen as g
import planner


class Refusal(unittest.TestCase):
    def test_valid_feeds_never_refused_and_no_journey_only_when_reference_agrees(self):
        refused = 0
        for seed in range(300):
            rng = g.rng_for(9000 + seed)
            stops, routes, trips = g.make_model(rng, n_stops=6, n_routes=3, max_len=4,
                                                trips_per_route=2, conn_prob=0.5, max_dwell=3)
            a, b, d = g.random_query(rng, stops)
            mc = rng.choice([0, 3, 5])
            net, (qa, qb, qd) = planner.load(g.render(stops, routes, trips, (a, b, d)))  # must not refuse
            got = planner.plan(net, qa, qb, qd, mc)
            want = g.reference(trips, a, b, d, mc)
            if got is None:
                refused += 1
                self.assertIsNone(want, f"seed {seed}: refused but reference reaches {want}")
            else:
                self.assertEqual(got[0], want, f"seed {seed}")
        self.assertGreater(refused, 5)


if __name__ == "__main__":
    unittest.main()
