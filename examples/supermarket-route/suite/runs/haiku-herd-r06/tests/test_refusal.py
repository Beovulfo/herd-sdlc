"""Attack: refusal. Every refusal is confirmed by a plain flood fill, and nothing the
program could serve is refused.

Refused: an unknown id, or a requested product with no reachable cell to pick from.
"""
import random
import unittest

from tests import gen


class RefusalTest(unittest.TestCase):
    def test_random_inputs_refused_exactly_when_flood_fill_says(self):
        rng = random.Random(21)
        refused = served = 0
        for trial in range(40):
            kind = rng.choice(["open", "aisles", "random"])
            h, w = rng.randint(3, 12), rng.randint(3, 12)
            rows = gen.make_rows(kind, h, w, rng)
            start = gen.start_of(rows)
            reach = gen.reachable(rows, start)
            every_cell = [(r, c) for r in range(h) for c in range(w) if rows[r][c] != "S"]
            chosen = rng.sample(every_cell, min(6, len(every_cell)))
            products = [(str(100 + i), f"{gen.NAMES[i % len(gen.NAMES)]}{i}", cell)
                        for i, cell in enumerate(chosen)]
            requested = rng.sample([pid for pid, _, _ in products], min(rng.randint(1, 4), len(products)))
            unknown = rng.random() < 0.2
            if unknown:
                requested = requested + ["999"]
            expect_refusal = unknown or any(
                not gen.can_be_picked(rows, reach, cell)
                for pid, _, cell in products if pid in requested
            )
            code, out, err, _ = gen.run_cli(gen.save(gen.store_text(rows, products, requested)))
            label = f"trial {trial}"
            self.assertNotIn("Traceback", err, label)
            if expect_refusal:
                self.assertEqual(code, 1, f"{label}: should refuse, stdout={out!r}")
                refused += 1
            else:
                self.assertEqual(code, 0, f"{label}: should serve, stderr={err!r}")
                served += 1
        self.assertGreater(refused, 0, "the random inputs should include refusals")
        self.assertGreater(served, 0, "the random inputs should include served baskets")


if __name__ == "__main__":
    unittest.main()
