"""C5: exact earliest arrival on any network shape, with any timetables."""

import random
import unittest

from tests import support as S


class TestAnyNetwork(unittest.TestCase):
    def check_family(self, rng, shape, count, **kwargs):
        for _ in range(count):
            model = S.gen_model(rng, shape, **kwargs)
            routes = S.expand(model)
            src, dst = rng.sample(model["stops"], 2)
            depart = rng.randrange(0, 1500)
            expected = S.oracle(routes, src, dst, depart, 3)
            code, out, err = S.run_doc(S.to_doc(rng, model, src, dst, depart, readable=True))
            if expected is None:
                self.assertEqual(code, 1, f"{shape}: {out}")
                continue
            self.assertEqual(code, 0, f"{shape}: {err}")
            self.assertEqual(S.check_output(out, routes, src, dst, depart, 3), expected,
                             f"{shape} {src}->{dst} at {depart}:\n{out}")

    def test_line_star_grid_loop(self):
        rng = random.Random(11)
        for shape in ("line", "star", "grid", "loop"):
            self.check_family(rng, shape, 12, n_stops=rng.randrange(6, 12), trips_per_route=4)

    def test_dense_and_disconnected(self):
        rng = random.Random(12)
        self.check_family(rng, "dense", 12, n_stops=12, n_routes=10, trips_per_route=4)
        self.check_family(rng, "disconnected", 12, n_stops=12, n_routes=10, trips_per_route=4)

    def test_random_networks_with_frequencies_and_late_times(self):
        rng = random.Random(13)
        self.check_family(rng, "random", 25, n_stops=14, n_routes=12, frequency_share=0.5)

    def test_bigger_random_networks(self):
        rng = random.Random(14)
        self.check_family(rng, "dense", 6, n_stops=40, n_routes=60, trips_per_route=6)


if __name__ == "__main__":
    unittest.main()
