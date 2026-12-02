"""C6: simulate prints one record per single-cell move or pick, for both routes."""

import re
import unittest

from tests.helpers import DATA, cli

RECORD = re.compile(r"^(optimized|list-order) step=(\d+) (move cell=\d+,\d+|pick item=\S+ cell=\d+,\d+) "
                    r"distance=\d+ time=\S+$")


class StepsTest(unittest.TestCase):
    def test_one_record_per_move_or_pick_for_both_routes(self):
        result = cli("simulate", "--map", f"{DATA}/corridor.json", "--items", "1:milk,2:eggs")
        self.assertEqual(result.returncode, 0, result.stderr)
        records = [l for l in result.stdout.splitlines() if RECORD.match(l)]
        opt = [l for l in records if l.startswith("optimized ")]
        lst = [l for l in records if l.startswith("list-order ")]
        self.assertEqual(len(opt), 4 + 2)  # 4 moves + 2 picks
        self.assertEqual(len(lst), 6 + 2)  # 6 moves + 2 picks
        self.assertEqual(sum(" pick " in l for l in opt), 2)
        self.assertEqual(sum(" pick " in l for l in lst), 2)
        self.assertEqual(len(records), len(result.stdout.splitlines()) - 3)

    def test_summary_only_prints_three_lines(self):
        result = cli("simulate", "--map", f"{DATA}/corridor.json", "--items", "1:milk,2:eggs", "--summary")
        self.assertEqual(result.stdout.splitlines(), [
            "optimized: distance=4 time=14", "list-order: distance=6 time=16", "saving=12.5%"])


if __name__ == "__main__":
    unittest.main()
