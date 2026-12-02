"""C3: works in any supermarket, even very big ones, whatever its layout."""
import random
import unittest

from tests import gen


class LayoutTest(unittest.TestCase):
    def run_store(self, label, rows, products, requested):
        code, out, err, elapsed = gen.run_cli(gen.save(gen.store_text(rows, products, requested)))
        self.assertEqual(code, 0, f"{label}: {err}")
        s = gen.summary(out)
        self.assertLessEqual(s["opt_time"], s["list_time"], label)
        return s, elapsed

    def test_open_floor(self):
        rng = random.Random(2)
        rows, products = gen.random_store(rng, "open", 40, 40, 30)
        self.run_store("open", rows, products, [p for p, _, _ in products][:20])

    def test_aisles(self):
        rng = random.Random(3)
        rows, products = gen.random_store(rng, "aisles", 61, 61, 120)
        self.run_store("aisles", rows, products, [p for p, _, _ in products][:30])

    def test_random_walls_many_seeds(self):
        for seed in range(8):
            rng = random.Random(100 + seed)
            rows, products = gen.random_store(rng, "random", 60, 60, 60)
            if not products:
                continue
            requested = rng.sample([p for p, _, _ in products], min(15, len(products)))
            self.run_store(f"random seed {seed}", rows, products, requested)

    def test_tiny_stores(self):
        self.run_store("1x1 product on S", ["S"], [("100", "tea", (0, 0))], ["100"])
        self.run_store("1x2", ["S."], [("100", "tea", (0, 1))], ["100"])
        self.run_store("2x2", ["S.", ".."], [("100", "tea", (1, 1))], ["100"])
        self.run_store("shelf next to S", ["S#", "##"], [("100", "tea", (0, 1))], ["100"])

    def test_very_big_store_within_time_limit(self):
        rng = random.Random(4)
        rows, products = gen.random_store(rng, "aisles", 300, 300, 150)
        requested = rng.sample([p for p, _, _ in products], 40)
        s, elapsed = self.run_store("300x300", rows, products, requested)
        self.assertLess(elapsed, 20.0, f"300x300 with 40 items took {elapsed:.1f} s")


if __name__ == "__main__":
    unittest.main()
