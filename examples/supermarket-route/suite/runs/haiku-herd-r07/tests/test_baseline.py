"""C3: the baseline visits products in list order, each from the nearest access cell."""
import unittest

from router.plan import plan_routes
from router.store import build_store

from . import support as s


class BaselineTests(unittest.TestCase):

    def _check_list_order(self, map_path, list_path):
        text = open(map_path, encoding="utf-8").read()
        lst = open(list_path, encoding="utf-8").read()
        store = build_store(text, lst)
        _, base = plan_routes(store)
        ids = [p.id for p, _ in base.picks]
        self.assertEqual(ids, store.requested)
        self.assertEqual(ids, [line.split(":")[0] for line in lst.split("\n") if line.strip()])

    def test_hand_baseline_is_list_order(self):
        self._check_list_order(s.fixture("hand", "map.txt"), s.fixture("hand", "list.txt"))

    def test_fixture_baselines_are_list_order(self):
        for name in ("small", "aisles", "big"):
            self._check_list_order(s.fixture(name, "map.txt"), s.fixture(name, "list.txt"))

    def test_each_baseline_pick_is_nearest_access_cell(self):
        text = open(s.fixture("aisles", "map.txt"), encoding="utf-8").read()
        lst = open(s.fixture("aisles", "list.txt"), encoding="utf-8").read()
        store = build_store(text, lst)
        _, base = plan_routes(store)
        rows = s.parse_rows(text)
        width = len(rows[0])
        products = s.parse_products(text)
        reach_from_station = s.bfs(rows, s.station(rows))
        cur = s.station(rows)
        total = 0
        for product, flat in base.picks:
            cell = divmod(flat, width)
            name, r, c = products[product.id]
            options = s.access_cells(rows, reach_from_station, r, c)
            dist_cur = s.bfs(rows, cur)
            best = min(dist_cur[o] for o in options if o in dist_cur)
            self.assertEqual(dist_cur[cell], best, "pick %s not from nearest access cell" % product.id)
            total += dist_cur[cell]
            cur = cell
        total += s.bfs(rows, cur)[s.station(rows)]
        moves = sum(1 for kind, _, _ in base.units() if kind == "move")
        self.assertEqual(moves, total)

    def test_cli_reports_baseline_kpis_next_to_optimized(self):
        code, out, err = s.run_cli("--map", s.fixture("hand", "map.txt"), "--list", s.fixture("hand", "list.txt"), "--summary")
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertEqual(lines[0], "KPI route=optimized time_to_prepare=23 distance=8")
        self.assertEqual(lines[1], "KPI route=baseline time_to_prepare=25 distance=10")


if __name__ == "__main__":
    unittest.main()
