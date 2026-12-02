"""Attack: refusal. Every refusal is confirmed by separate, simpler code (own flood fill
and own pick-cell rule) on generated inputs, and nothing servable is refused."""
import random
import unittest

from routeopt.sim import simulate
from routeopt.store import RouteError
from tests import indep


def _random_case(rng):
    w, h = rng.randint(3, 9), rng.randint(3, 9)
    rows = [["#" if rng.random() < 0.4 else "." for _ in range(w)] for _ in range(h)]
    cells = [(x, y) for y in range(h) for x in range(w)]
    s, e = rng.sample(cells, 2)
    rows[s[1]][s[0]] = "S"
    rows[e[1]][e[0]] = "E"
    n = rng.randint(1, 4)
    prods = []
    for i in range(n):
        x, y = rng.choice(cells)
        prods.append((f"P{i}", f"n{i}", x, y))
    text = "GRID\n" + "\n".join("".join(r) for r in rows) + "\nPRODUCTS\n" + \
        "\n".join(f"{p}|{nm}|{x}|{y}" for p, nm, x, y in prods) + "\n"
    req = [p[0] for p in prods if rng.random() < 0.7] or [prods[0][0]]
    lst = "\n".join(f"{p}:{nm}" for p, nm, _, _ in prods if p in req) + "\n"
    return text, lst, req, prods, (rows, s, e)


def _own_expected_refusal(rows, s, e, prods, req):
    """True when the program must refuse, decided by plain search."""
    reach = indep.bfs(rows, s)
    if e not in reach:
        return True
    for pid, nm, x, y in prods:
        if pid in req:
            cands = indep.pick_cells(rows, (x, y))
            if not any(c in reach for c in cands):
                return True
    return False


class RefusalTests(unittest.TestCase):
    def test_refusals_match_plain_search_both_ways(self):
        rng = random.Random(2024)
        refused = served = 0
        for _ in range(400):
            text, lst, req, prods, (rows, s, e) = _random_case(rng)
            want = _own_expected_refusal(rows, (s[0], s[1]), (e[0], e[1]), prods, req)
            try:
                simulate(text, lst)
                got = False
            except RouteError:
                got = True
            self.assertEqual(got, want, f"map:\n{text}\nlist:\n{lst}")
            if want:
                refused += 1
            else:
                served += 1
        self.assertGreater(refused, 20)
        self.assertGreater(served, 20)


if __name__ == "__main__":
    unittest.main()
