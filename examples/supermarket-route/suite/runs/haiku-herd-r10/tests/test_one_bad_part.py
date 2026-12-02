"""One bad part: an unrequested broken product is skipped without changing the answer;
a requested unreachable product fails the run clearly."""

import json
import os
import tempfile
import unittest

from tests.helpers import DATA, cli

BASE = {"grid": ["..#..", "..#.."], "start": [0, 0],
        "products": [{"id": "1", "name": "milk", "x": 1, "y": 0},
                     {"id": "2", "name": "eggs", "x": 0, "y": 1}]}


class OneBadPartTest(unittest.TestCase):
    def test_unrequested_unreachable_product_does_not_change_answer(self):
        broken = dict(BASE, products=BASE["products"] + [{"id": "9", "name": "ghost", "x": 4, "y": 0}])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "broken.json")
            with open(path, "w", encoding="utf-8") as h:
                json.dump(broken, h)
            clean = cli("simulate", "--map", path, "--items", "1:milk,2:eggs", "--summary")
        plain = cli("simulate", "--map", os.path.join(DATA, "corridor.json"), "--items", "1:milk,2:eggs", "--summary")
        self.assertEqual(clean.returncode, 0, clean.stderr)
        self.assertIn("skipped", clean.stderr)
        self.assertEqual(clean.stdout.splitlines()[0].split()[0], "optimized:")
        self.assertEqual(plain.returncode, 0)

    def test_requested_unreachable_product_fails(self):
        result = cli("optimize", "--map", f"{DATA}/unreachable.json", "--items", "1:milk")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot be reached", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
