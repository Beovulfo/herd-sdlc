"""Attack recount: every printed number recomputed from the trace or the rows with separate code."""
import random
import re
import tempfile
import unittest

from tests.helpers import distances_from, find, map_text, parse_trace, pick_cell, random_store, run_cli, write


def list_order_recount(rows, products, listed):
    """Distance and time of the list-order route, by plain BFS between consecutive cells."""
    by_id = {pid: (r, c) for pid, _, r, c in products}
    reach = distances_from(rows, find(rows, "S")[0])
    cells = [find(rows, "S")[0]]
    for pid in listed:
        cells.append(pick_cell(rows, by_id[pid], reach))
    cells.append(find(rows, "E")[0])
    total = 0
    for a, b in zip(cells, cells[1:]):
        total += distances_from(rows, a)[b]
    return total, total + 2 * len(listed)


def parse_kv(line):
    return {k: float(v) for k, v in re.findall(r"(\w+)=([\d.]+)", line)}


class RecountTests(unittest.TestCase):
    def _recount_case(self, rows, products, listed):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "m.txt", map_text(rows, products, listed))
            solve = run_cli("solve", path)
            trace = run_cli("simulate", path)
        self.assertEqual(solve.returncode, 0, solve.stderr)
        self.assertEqual(trace.returncode, 0, trace.stderr)
        lines = solve.stdout.splitlines()
        records = parse_trace(trace.stdout)

        moves = sum(1 for rec in records if rec["action"] == "move")
        picks = sum(1 for rec in records if rec["action"] == "pick")
        self.assertEqual(picks, len(listed))
        opt_distance = moves
        opt_time = moves * 1.0 + picks * 2.0
        self.assertEqual(records[-1]["distance_covered"], opt_distance)
        self.assertEqual(records[-1]["time_to_prepare_basket"], opt_time)

        base_distance, base_time = list_order_recount(rows, products, listed)
        printed_base = parse_kv(lines[2])
        printed_opt = parse_kv(lines[3])
        self.assertEqual(printed_base["distance"], base_distance)
        self.assertEqual(printed_base["time"], base_time)
        self.assertEqual(printed_opt["distance"], opt_distance)
        self.assertEqual(printed_opt["time"], opt_time)
        self.assertLessEqual(opt_distance, base_distance)

        saving = 100.0 * (base_time - opt_time) / base_time
        printed_saving = float(lines[4].split("=", 1)[1])
        self.assertAlmostEqual(printed_saving, saving, places=1)

    def test_random_stores_recount(self):
        for seed in range(6):
            rng = random.Random(700 + seed)
            rows, products = random_store(rng, 16, 16, 8)
            listed = [pid for pid, _, _, _ in rng.sample(products, min(6, len(products)))]
            with self.subTest(seed=seed):
                self._recount_case(rows, products, listed)

    def test_collision_input_recount(self):
        rows = ["S...E", "....."]
        products = [("1", "milk", 0, 2), ("2", "eggs", 0, 2), ("3", "milk", 1, 0)]
        self._recount_case(rows, products, ["1", "2", "3"])


if __name__ == "__main__":
    unittest.main()
