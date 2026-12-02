"""C5: for at most 7 requested products, the optimized distance equals the brute-force
minimum over all pick orders (and all pick cells). Brute force uses tests.indep only."""
import itertools
import random
import unittest

from routeopt.gen import make_map, random_list
from routeopt.sim import simulate
from tests import indep


def brute_min(map_text, pids):
    rows, start, end, products = indep.parse_map(map_text)
    cands = {p: indep.pick_cells(rows, products[p][1:]) for p in pids}
    cands = {p: [c for c in cs if c in indep.bfs(rows, start)] for p, cs in cands.items()}
    dist = {}

    def d(a, b):
        if a not in dist:
            dist[a] = indep.bfs(rows, a)
        return dist[a][b]

    best = None
    for order in itertools.permutations(pids):
        for choice in itertools.product(*[cands[p] for p in order]):
            cur = start
            total = 0
            for c in choice:
                total += d(cur, c)
                cur = c
            total += d(cur, end)
            if best is None or total < best:
                best = total
    return best


class OptimalTests(unittest.TestCase):
    def test_hand_case_is_optimal(self):
        from routeopt.gen import HAND_MAP
        self.assertEqual(brute_min(HAND_MAP, ["P1", "P2", "P3"]), 6)

    def test_random_small_stores_match_brute_force(self):
        cases = 0
        for fam in ("aisles", "hall", "islands", "ring", "random", "maze"):
            for seed in range(3):
                m, items = make_map(fam, 9, 7, seed=seed * 7 + 1, n_products=6)
                k = 5 if fam != "random" else 4
                lst = random_list(items, k, seed=seed)
                pids = [ln.split(":")[0] for ln in lst.splitlines() if ln]
                st, summ = simulate(m, lst)
                got = int(summ[0].split("distance=")[1])
                want = brute_min(m, pids)
                self.assertEqual(got, want, (fam, seed))
                cases += 1
        self.assertGreater(cases, 15)

    def test_seven_aisle_products(self):
        rng = random.Random(9)
        m, items = make_map("hall", 10, 8, seed=21, n_products=7)
        lst = random_list(items, 7, seed=21)
        pids = [ln.split(":")[0] for ln in lst.splitlines() if ln]
        _, summ = simulate(m, lst)
        self.assertEqual(int(summ[0].split("distance=")[1]), brute_min(m, pids))


if __name__ == "__main__":
    unittest.main()
