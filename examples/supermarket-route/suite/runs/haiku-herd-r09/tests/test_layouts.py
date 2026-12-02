import itertools
import unittest

from routeopt.gen import FAMILIES, generate
from routeopt.mapio import parse_list_lines, parse_map, resolve_list
from routeopt.sim import compare, simulate
from tests.helpers import bfs_len


def _load(text, requested):
    store = parse_map(text)
    products = resolve_list(parse_list_lines("\n".join(requested)), store)
    return store, products


class LayoutTests(unittest.TestCase):
    def test_every_family_picks_each_item_once_and_never_longer(self):
        for family in FAMILIES:
            for seed in range(4):
                text, requested = generate(family, 24, 36, 30, seed, n_requested=12)
                store, products = _load(text, requested)
                planner, listed, optimized, kl, ko = compare(store, products)
                picked = [s.pid for s in optimized[1:-1]]
                self.assertEqual(sorted(picked), sorted(requested), (family, seed))
                self.assertLessEqual(ko.distance_m, kl.distance_m + 1e-9, (family, seed))
                pick_events = [e for e in simulate(planner, optimized) if e.event.startswith("pick")]
                self.assertEqual(len(pick_events), len(requested))

    def test_small_lists_within_15_percent_of_brute_force(self):
        for family in FAMILIES:
            for seed in range(3):
                text, requested = generate(family, 14, 20, 20, 100 + seed, n_requested=5)
                store, products = _load(text, requested)
                planner, _, optimized, _, ko = compare(store, products)
                grid = store.grid
                # start cell and the pick cell of every requested product, from the planner's stops
                start = planner.coords(optimized[0].cell)
                faces = [planner.coords(s.cell) for s in optimized[1:-1]]
                best = None
                for perm in itertools.permutations(faces):
                    seq = [start, *perm, start]
                    total = sum(bfs_len(grid, seq[k], seq[k + 1]) for k in range(len(seq) - 1))
                    best = total if best is None else min(best, total)
                self.assertLessEqual(ko.distance_m, 1.15 * best + 1e-9, (family, seed))

    def test_degenerate_single_product_on_start(self):
        text = "[grid]\nS\n[products]\nA1:Salt @ 0,0\n"
        store, products = _load(text, ["A1"])
        _, _, _, kl, ko = compare(store, products)
        self.assertEqual(kl.distance_m, 0.0)
        self.assertEqual(ko.distance_m, 0.0)
        self.assertEqual(kl.picks, 1)

    def test_degenerate_two_by_two(self):
        text = "[grid]\nS.\n..\n[products]\nA1:Salt @ 1,1\nB2:Tea @ 0,1\n"
        store, products = _load(text, ["A1", "B2"])
        planner, _, optimized, kl, ko = compare(store, products)
        self.assertLessEqual(ko.distance_m, kl.distance_m)
        self.assertEqual(sorted(s.pid for s in optimized[1:-1]), ["A1", "B2"])


if __name__ == "__main__":
    unittest.main()
