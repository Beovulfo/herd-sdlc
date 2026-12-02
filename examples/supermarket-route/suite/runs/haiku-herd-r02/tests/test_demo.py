import unittest

from routeopt.api import solve
from routeopt.generate import generate

from tests.support import check_tour


class DemoTest(unittest.TestCase):
    """40 random-order items on generated shelf-and-aisle stores, seeds 1 to 5.
    The saving is measured by the simulator; nothing is hard-coded."""

    def _saving(self, width, height, seed):
        text = generate("aisles", seed, width, height, n=200, list_size=40, order="random")
        sol = solve(text)
        check_tour(self, text, sol)
        return sol

    def test_saves_more_than_30_percent_time_on_120x80(self):
        for seed in range(1, 6):
            sol = self._saving(120, 80, seed)
            self.assertGreater(sol.time_saving, 30.0, f"seed {seed}: {sol.time_saving:.1f}%")

    def test_saves_more_than_30_percent_time_on_300x200(self):
        for seed in range(1, 6):
            sol = self._saving(300, 200, seed)
            self.assertGreater(sol.time_saving, 30.0, f"seed {seed}: {sol.time_saving:.1f}%")


if __name__ == "__main__":
    unittest.main()
