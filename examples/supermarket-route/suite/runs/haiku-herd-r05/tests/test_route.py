"""C2: the route visits every requested product, ends at the exit, and is the brute-force optimum for small lists."""
import itertools
import random
import unittest

from routeopt.model import parse_list, parse_store
from routeopt.planner import Problem, best_order, route_length, distance_matrix
from tests.helpers import distances_from, map_text, random_store

TINY = """[map]
S.....E
[products]
1:milk@0,5
2:eggs@0,2
[list]
1:milk
2:eggs
"""


def brute_force_length(rows, points, n):
    """Independent optimum: try every order with plain BFS distances between points."""
    h, w = len(rows), len(rows[0])
    cells = [divmod(p, w) for p in points]
    dist = [distances_from(rows, cells[a]) for a in range(len(cells))]

    def d(a, b):
        return dist[a][cells[b]]

    best = None
    for perm in itertools.permutations(range(1, n + 1)):
        seq = (0,) + perm + (n + 1,)
        total = sum(d(seq[i], seq[i + 1]) for i in range(len(seq) - 1))
        if best is None or total < best:
            best = total
    return best


class RouteTests(unittest.TestCase):
    def test_tiny_case_puts_eggs_first(self):
        store = parse_store(TINY)
        problem = Problem(store, parse_list(TINY, store))
        self.assertEqual(best_order(problem), [2, 1])

    def test_matches_brute_force_for_small_lists(self):
        for seed in range(12):
            rng = random.Random(seed)
            rows, products = random_store(rng, 9, 11, 7)
            text = map_text(rows, products)
            store = parse_store(text)
            count = rng.randint(1, 6)
            ids = [pid for pid, _, _, _ in rng.sample(products, min(count, len(products)))]
            problem = Problem(store, ids)
            n = problem.n
            order = best_order(problem)
            self.assertEqual(sorted(order), list(range(1, n + 1)), "order must visit each product once")
            matrix = distance_matrix(problem)
            got = route_length(matrix, [0] + order + [n + 1])
            want = brute_force_length(rows, problem.points, n)
            with self.subTest(seed=seed, n=n):
                self.assertEqual(got, want)

    def test_never_worse_than_list_order_for_larger_lists(self):
        for seed in range(3):
            rng = random.Random(100 + seed)
            rows, products = random_store(rng, 30, 30, 25)
            store = parse_store(map_text(rows, products))
            ids = [pid for pid, _, _, _ in products]
            problem = Problem(store, ids)
            order = best_order(problem)
            matrix = distance_matrix(problem)
            listed = list(range(1, problem.n + 1))
            self.assertLessEqual(route_length(matrix, [0] + order + [problem.n + 1]),
                                 route_length(matrix, [0] + listed + [problem.n + 1]))
            self.assertEqual(sorted(order), listed)


if __name__ == "__main__":
    unittest.main()
