import os
import unittest

from routeopt.mapio import InputError, load_requested, parse_list_lines, parse_map, resolve_list
from routeopt.sim import compare
from tests.helpers import DATA, run_cli


class PartialTests(unittest.TestCase):
    def test_requested_unreachable_product_fails_the_run(self):
        r = run_cli("summary", os.path.join(DATA, "walled_item.map"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cannot be reached from the start", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_unrequested_unreachable_product_is_ignored(self):
        path = os.path.join(DATA, "walled_item.map")
        with open(path, encoding="utf-8") as fh:
            text = fh.read().split("[list]")[0]
        store = parse_map(text)
        products = resolve_list(parse_list_lines("B1:Bread"), store)
        _, _, _, kl, ko = compare(store, products)
        self.assertGreater(kl.time_s, 0)
        self.assertIn("W1", store.products)


if __name__ == "__main__":
    unittest.main()
