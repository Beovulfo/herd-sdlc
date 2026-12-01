"""C4: a big network (5000 stops, 20000 trips, about 300k stop times) runs under 10 seconds."""

import os
import random
import tempfile
import time
import unittest

from tests import support as S


def big_network_text(rng, stops=5000, trips=20000):
    lines = [f"stop S{i} Stop number {i}" for i in range(stops)]
    for t in range(trips):
        length = rng.randint(10, 20)
        seq = [rng.randrange(stops) for _ in range(length)]
        cur = rng.randint(6 * 60, 22 * 60)
        tokens = []
        for stop in seq:
            dep = cur + rng.randint(0, 1)
            tokens.append(f"S{stop}@{cur // 60}:{cur % 60:02d}/{dep // 60}:{dep % 60:02d}")
            cur = dep + rng.randint(1, 5)
        lines.append(f"trip R{t % 400} " + " ".join(tokens))
    return "\n".join(lines) + "\n"


class ScaleTest(unittest.TestCase):
    def test_big_network_within_time_limit(self):
        rng = random.Random(42)
        text = big_network_text(rng)
        path = S.write_text(text)
        try:
            start = time.monotonic()
            result = S.run_cli(path, "S0", "S4999", "07:00")
            elapsed = time.monotonic() - start
        finally:
            os.unlink(path)
        self.assertIn(result.returncode, (0, 2), result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertLess(elapsed, 10.0, f"took {elapsed:.1f} s")

    def test_degenerate_networks(self):
        one = S.run_cli_text("stop A Alpha\n", "A", "A", "08:00")
        self.assertEqual(one.returncode, 0, one.stderr)
        self.assertEqual(one.stdout.strip(), "Arrive A at 08:00")
        none = S.run_cli_text("stop A Alpha\nstop B Beta\n", "A", "B", "08:00")
        self.assertEqual(none.returncode, 2, none.stderr)


if __name__ == "__main__":
    unittest.main()
