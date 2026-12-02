"""C1: earliest arrival, with the buses and change stops, matches a reference answer."""
import unittest

from tests import _gen as g
import planner

HAND = """stop A Alpha
stop B Beta
stop C Gamma
stop D Delta
route R1 A B C
route R2 B D
trip T1 R1 08:00 08:10 08:20
trip T2 R2 08:12 08:25
trip T3 R2 08:15 08:30
conn T4 C 08:23 D 08:28
query A D 07:55
"""


class Earliest(unittest.TestCase):
    def test_hand_case_takes_the_change_at_C(self):
        net, (a, b, d) = planner.load(HAND)
        arrival, legs = planner.plan(net, a, b, d, 3)
        self.assertEqual(g.fmt(arrival), "08:28")
        self.assertEqual([(t, f, g.fmt(dep), to, g.fmt(arr)) for t, f, dep, to, arr in legs],
                         [("T1", "A", "08:00", "C", "08:20"), ("T4", "C", "08:23", "D", "08:28")])

    def test_random_networks_match_reference(self):
        for seed in range(200):
            rng = g.rng_for(seed)
            stops, routes, trips = g.make_model(rng, n_stops=6, n_routes=3, max_len=4,
                                                trips_per_route=2, conn_prob=0.3, max_dwell=5)
            a, b, d = g.random_query(rng, stops)
            mc = rng.choice([0, 1, 3, 5])
            text = g.render(stops, routes, trips, (a, b, d))
            net, (qa, qb, qd) = planner.load(text)
            got = planner.plan(net, qa, qb, qd, mc)
            want = g.reference(trips, a, b, d, mc)
            if want is None:
                self.assertIsNone(got, f"seed {seed}")
                continue
            self.assertIsNotNone(got, f"seed {seed}: planner found no journey, reference {want}")
            arrival, legs = got
            self.assertEqual(arrival, want, f"seed {seed}")
            lines = [f"ride {t} {f} {g.fmt(dp)} {to} {g.fmt(ar)}" for t, f, dp, to, ar in legs]
            problem = g.check_journey(lines, trips, a, b, d, mc, arrival)
            self.assertIsNone(problem, f"seed {seed}: {problem}")


if __name__ == "__main__":
    unittest.main()
