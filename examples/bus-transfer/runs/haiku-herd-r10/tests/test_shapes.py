"""C3: correct answers on many network shapes and timetables, not only one."""
import unittest

from tests import _gen as g
import planner


def families():
    """(name, kwargs) for make_model: line-like, star-like, dense, overnight, sparse, duplicate times."""
    return [
        ("line", dict(n_stops=8, n_routes=2, max_len=8, trips_per_route=3)),
        ("star", dict(n_stops=7, n_routes=6, max_len=3, trips_per_route=2)),
        ("grid", dict(n_stops=9, n_routes=8, max_len=4, trips_per_route=3)),
        ("overnight", dict(n_stops=6, n_routes=3, max_len=4, trips_per_route=3, day_span=1400, max_run=40)),
        ("sparse", dict(n_stops=12, n_routes=2, max_len=3, trips_per_route=2)),
        ("duplicate", dict(n_stops=5, n_routes=3, max_len=4, trips_per_route=3, day_span=0, max_run=0)),
        ("all-conn", dict(n_stops=6, n_routes=4, max_len=4, trips_per_route=2, conn_prob=1.0, max_dwell=6)),
    ]


class Shapes(unittest.TestCase):
    def test_families_match_reference(self):
        for name, kw in families():
            for seed in range(40):
                rng = g.rng_for(1000 * len(name) + seed)
                stops, routes, trips = g.make_model(rng, **kw)
                a, b, d = g.random_query(rng, stops, depart_max=1500)
                mc = rng.choice([0, 3, 7])
                net, (qa, qb, qd) = planner.load(g.render(stops, routes, trips, (a, b, d)))
                got = planner.plan(net, qa, qb, qd, mc)
                want = g.reference(trips, a, b, d, mc)
                if want is None:
                    self.assertIsNone(got, f"{name} seed {seed}")
                else:
                    self.assertIsNotNone(got, f"{name} seed {seed}")
                    self.assertEqual(got[0], want, f"{name} seed {seed}")

    def test_non_fifo_overtaking_buses(self):
        # T_slow leaves A first but reaches C later than T_fast, which leaves after it.
        text = """stop A a
stop B b
stop C c
route S A B C
route F A C
trip TS S 08:00 08:10 09:00
trip TF F 08:05 08:30
query A C 07:00
"""
        net, (a, b, d) = planner.load(text)
        arrival, legs = planner.plan(net, a, b, d, 3)
        self.assertEqual(g.fmt(arrival), "08:30")
        self.assertEqual(legs[0][0], "TF")

    def test_overtaking_bus_is_found_at_a_change_stop(self):
        # Reaching B by bus X at 08:10; bus Y leaves B at 08:13 and is slow,
        # bus Z leaves B at 08:20 and is fast. Earliest must be Z.
        text = """stop A a
stop B b
stop C c
route X A B
route Y B C
route Z B C
trip TX X 08:00 08:10
trip TY Y 08:13 09:50
trip TZ Z 08:20 08:40
query A C 07:00
"""
        net, (a, b, d) = planner.load(text)
        arrival, legs = planner.plan(net, a, b, d, 3)
        self.assertEqual(g.fmt(arrival), "08:40")
        self.assertEqual([x[0] for x in legs], ["TX", "TZ"])


if __name__ == "__main__":
    unittest.main()
