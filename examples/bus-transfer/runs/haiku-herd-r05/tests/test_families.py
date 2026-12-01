"""C3: correct answers on shaped networks (disconnected, loops, overnight, twins, calendars, one stop, random)."""

import random
import unittest

from tests.support import brute, date_of, planner_query, random_model, random_query, recount

FAMILIES = {
    "disconnected": dict(islands=True, n_stops=8, n_trips=10),
    "loops": dict(loops=True, n_stops=3, n_trips=8),
    "overnight": dict(overnight=True, n_stops=6, n_trips=8),
    "simultaneous": dict(twins=True, n_stops=5, n_trips=8, loops=False),
    "calendar": dict(services=True, n_stops=6, n_trips=10),
    "single stop": dict(n_stops=1, n_trips=3),
    "random": dict(n_stops=12, n_trips=25),
}


class TestFamilies(unittest.TestCase):
    def check_family(self, name, kwargs, seeds=40):
        journeys = 0
        for seed in range(seeds):
            rng = random.Random(f"{name}-{seed}")
            m = random_model(rng, **kwargs)
            src, dst, depart, date = random_query(rng, m, overnight=kwargs.get("overnight", False))
            want = brute(m, src, dst, depart, date_of(date))
            got = planner_query(m, src, dst, depart, date)
            if want is None:
                self.assertIsNone(got, f"{name} seed {seed}: journey where brute force has none")
                continue
            self.assertIsNotNone(got, f"{name} seed {seed}: no journey, brute force arrives {want}")
            self.assertEqual(recount(got, m, src, dst, depart, date), want, f"{name} seed {seed}")
            journeys += 1
        return journeys

    def test_each_family_matches_brute_force(self):
        for name, kwargs in FAMILIES.items():
            with self.subTest(family=name):
                self.assertGreater(self.check_family(name, kwargs), 0, f"{name}: no journey tested")

    def test_overnight_times_past_midnight_are_served(self):
        rng = random.Random(5)
        m = random_model(rng, overnight=True, n_stops=6, n_trips=12)
        for tid, _, _, rows in m["trips"]:
            self.assertTrue(all(a >= 0 for _, a, _ in rows))
        # a trip that runs at 25:10 reaches its stops on the next day's clock
        stops = {"A": "Alpha", "B": "Bravo"}
        trips = [("N1", "R1", "ALL", [("A", 25 * 3600 + 600, 25 * 3600 + 600),
                                      ("B", 25 * 3600 + 1200, 25 * 3600 + 1200)])]
        from tests.support import model
        text = planner_query(model(stops, trips), "A", "B", 25 * 3600)
        self.assertIn("ARRIVE 25:20:00", text)

    def test_disconnected_networks_refuse_cleanly(self):
        from tests.support import model
        stops = {"A": "Alpha", "B": "Bravo", "C": "Charlie"}
        trips = [("T1", "R1", "ALL", [("A", 100, 100), ("B", 200, 200)])]
        self.assertIsNone(planner_query(model(stops, trips), "A", "C", 0))

    def test_generated_large_network_recounts(self):
        # 5,000 stops, 400 routes, 40,000 trips would be the C4 size; this is a 2,000-trip slice.
        rng = random.Random(77)
        m = random_model(rng, n_stops=300, n_trips=2000, loops=False)
        src, dst = "S0", "S299"
        text = planner_query(m, src, dst, 0)
        if text is not None:
            recount(text, m, src, dst, 0)


if __name__ == "__main__":
    unittest.main()
