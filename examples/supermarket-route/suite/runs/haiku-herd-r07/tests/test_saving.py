"""C4: the optimized route saves more than 30% of time-to-prepare versus the list-order route."""
import random
import unittest

from router.plan import plan_routes
from router.store import build_store
from router.simulate import simulate

from . import support as s


def _time_of(route):
    last = None
    for last in simulate(route.units()):
        pass
    return last.time if last else 0


def _saving(text, lst):
    store = build_store(text, lst)
    opt, base = plan_routes(store)
    t_opt, t_base = _time_of(opt), _time_of(base)
    return 100.0 * (t_base - t_opt) / t_base


class SavingTests(unittest.TestCase):

    def test_included_fixtures_save_more_than_30_percent(self):
        for name in ("small", "aisles", "big"):
            text = open(s.fixture(name, "map.txt"), encoding="utf-8").read()
            lst = open(s.fixture(name, "list.txt"), encoding="utf-8").read()
            saving = _saving(text, lst)
            self.assertGreater(saving, 30.0, "%s saves only %.1f%%" % (name, saving))

    def test_cli_summary_reports_more_than_30_percent(self):
        for name in ("small", "aisles", "big"):
            code, out, err = s.run_cli(
                "--map", s.fixture(name, "map.txt"), "--list", s.fixture(name, "list.txt"), "--summary")
            self.assertEqual(code, 0, err)
            time_line = [line for line in out.splitlines() if line.startswith("SAVING time=")][0]
            self.assertGreater(float(time_line.split("=")[1].rstrip("%")), 30.0, time_line)

    def test_twenty_seeded_random_lists_of_10_to_30_items(self):
        text = open(s.fixture("aisles", "map.txt"), encoding="utf-8").read()
        products = list(s.parse_products(text).items())
        products = [(pid, name, r, c) for pid, (name, r, c) in products]
        rng = random.Random(20260)
        for trial in range(20):
            size = rng.randint(10, 30)
            lst = s.shuffled_list(products, size, rng)
            saving = _saving(text, "\n".join(lst) + "\n")
            self.assertGreater(saving, 30.0, "trial %d (%d items) saves only %.1f%%" % (trial, size, saving))


if __name__ == "__main__":
    unittest.main()
