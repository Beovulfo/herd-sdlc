"""Recount attack: every number the printed journey reports (ride times, change gaps,
arrival) is recomputed from the output and the timetable by separate code."""
import unittest

from tests import _gen as g


class Recount(unittest.TestCase):
    def test_printed_numbers_agree_with_timetable(self):
        checked = 0
        for seed in range(40):
            rng = g.rng_for(5000 + seed)
            stops, routes, trips = g.make_model(rng, n_stops=7, n_routes=4, max_len=4,
                                                trips_per_route=2, conn_prob=0.4, max_dwell=4)
            if seed % 3 == 0:  # collision: a second identical trip with a different id
                t0 = trips[0]
                trips.append((t0[0] + "x", t0[1], t0[2], t0[3], t0[4]))
            a, b, d = g.random_query(rng, stops)
            mc = rng.choice([0, 2, 3, 6])
            path = g.write_tmp(g.render(stops, routes, trips, (a, b, d)))
            res = g.run_cli(path, "--min-change", str(mc))
            if res.returncode == 3:
                self.assertIsNone(g.reference(trips, a, b, d, mc), f"seed {seed}")
                continue
            self.assertEqual(res.returncode, 0, f"seed {seed}: {res.stderr}")
            lines = res.stdout.splitlines()
            self.assertTrue(lines[-1].startswith("arrive "))
            problem = g.check_journey(lines[:-1], trips, a, b, d, mc, g.tm(lines[-1].split()[1]))
            self.assertIsNone(problem, f"seed {seed}: {problem}")
            self.assertEqual(g.tm(lines[-1].split()[1]), g.reference(trips, a, b, d, mc), f"seed {seed}")
            checked += 1
        self.assertGreater(checked, 5)


if __name__ == "__main__":
    unittest.main()
