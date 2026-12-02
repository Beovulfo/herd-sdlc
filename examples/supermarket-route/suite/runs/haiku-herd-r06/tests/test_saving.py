"""C2: optimized basket time is below 70% of list-order time (more than 30% saved).

Large aisle stores, 20 random lists of 15 to 40 items each.
"""
import random
import unittest

from tests import gen


class SavingTest(unittest.TestCase):
    def test_twenty_random_lists_save_more_than_thirty_percent(self):
        rng = random.Random(7)
        rows, products = gen.random_store(rng, "aisles", 61, 61, 150)
        self.assertGreaterEqual(len(products), 40)
        pids = [pid for pid, _, _ in products]
        worst = None
        for trial in range(20):
            n = rng.randint(15, 40)
            requested = rng.sample(pids, n)
            code, out, err, _ = gen.run_cli(gen.save(gen.store_text(rows, products, requested)))
            self.assertEqual(code, 0, err)
            s = gen.summary(out)
            ratio = s["opt_time"] / s["list_time"]
            if worst is None or ratio > worst[0]:
                worst = (ratio, trial, n)
            self.assertLess(
                s["opt_time"], 0.7 * s["list_time"],
                f"trial {trial} with {n} items: optimized {s['opt_time']} vs list-order {s['list_time']}",
            )
        self.assertIsNotNone(worst)


if __name__ == "__main__":
    unittest.main()
