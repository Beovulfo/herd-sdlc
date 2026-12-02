"""C4: the route visits each requested product once, moves only between adjacent
walkable cells, starts at S and ends at E. Checked with tests.indep only."""
import unittest

from routeopt.gen import make_map, random_list, FAMILIES, HAND_MAP, HAND_LIST
from routeopt.sim import simulate
from tests import indep


def check_route(map_text, steps, requested):
    rows, start, end, products = indep.parse_map(map_text)
    pos = start
    picked = []
    for s in steps:
        if s["kind"] == "move":
            new = s["at"]
            assert indep.walkable(rows, new), f"step {s['n']} moves onto a wall {new}"
            assert indep.is_adjacent(pos, new), f"step {s['n']} is not a neighbour move"
            pos = new
        else:
            assert s["at"] == pos, f"step {s['n']} picks away from the position"
            name, x, y = products[s["pid"]]
            assert pos in indep.pick_cells(rows, (x, y)), \
                f"step {s['n']} picks {s['pid']} from a cell that does not reach it"
            picked.append(s["pid"])
    assert pos == end, f"route ends at {pos}, not E {end}"
    assert sorted(picked) == sorted(requested), \
        f"picked {sorted(picked)}, requested {sorted(requested)}"
    assert len(set(picked)) == len(picked), "a product was picked twice"


class ValidityTests(unittest.TestCase):
    def test_hand_case(self):
        steps, _ = simulate(HAND_MAP, HAND_LIST)
        steps, _ = indep.parse_steps(steps)
        check_route(HAND_MAP, steps, ["P1", "P2", "P3"])

    def test_generated_layouts(self):
        for fam in FAMILIES:
            for seed in range(3):
                m, items = make_map(fam, 30, 24, seed=seed, n_products=8)
                lst = random_list(items, 6, seed=seed)
                st, _ = simulate(m, lst)
                steps, _ = indep.parse_steps(st)
                requested = [ln.split(":")[0] for ln in lst.splitlines() if ln]
                check_route(m, steps, requested)


if __name__ == "__main__":
    unittest.main()
