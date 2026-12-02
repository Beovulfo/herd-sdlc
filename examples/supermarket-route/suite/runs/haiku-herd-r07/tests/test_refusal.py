"""Attack: refusal. A product is refused exactly when no walk from the station reaches it;
checked against a plain flood fill on generated maps, so nothing reachable is refused."""
import os
import random
import tempfile
import unittest

from . import support as s


def _write(text):
    handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
    handle.write(text)
    handle.close()
    return handle.name


class RefusalTests(unittest.TestCase):

    def test_unreachable_requested_refused_reachable_served(self):
        for seed in range(1, 7):
            rng = random.Random(seed)
            grid, products = s.maze_map(13, 19, 14, rng, density=0.42)
            text = s.map_text(grid, products)
            reach_ids = set(s.reachable_products(text))
            all_ids = [p[0] for p in products]
            unreachable = [pid for pid in s.parse_products(text) if pid not in reach_ids]
            # every product in the map that the flood fill calls unreachable must be refused when requested
            for pid in unreachable[:3]:
                name = s.parse_products(text)[pid][0]
                path = _write(text)
                lst = _write("%s:%s\n" % (pid, name))
                try:
                    code, out, err = s.run_cli("--map", path, "--list", lst, "--summary")
                finally:
                    os.unlink(path)
                    os.unlink(lst)
                self.assertNotEqual(code, 0, "seed %d: unreachable %s was served" % (seed, pid))
                self.assertNotIn("Traceback", err)
            # reachable requested products must be served
            served = [pid for pid in all_ids if pid in reach_ids][:4]
            if served:
                names = s.parse_products(text)
                path = _write(text)
                lst = _write("".join("%s:%s\n" % (pid, names[pid][0]) for pid in served))
                try:
                    code, out, err = s.run_cli("--map", path, "--list", lst, "--summary")
                finally:
                    os.unlink(path)
                    os.unlink(lst)
                self.assertEqual(code, 0, "seed %d: reachable products refused: %s" % (seed, err))

    def test_id_not_in_map_refused(self):
        path = _write(open(s.fixture("hand", "map.txt"), encoding="utf-8").read())
        lst = _write("1:Milk\n77:Ghost\n")
        try:
            code, out, err = s.run_cli("--map", path, "--list", lst)
        finally:
            os.unlink(path)
            os.unlink(lst)
        self.assertEqual(code, 2)
        self.assertIn("not in the map", err)

    def test_bad_cell_refused(self):
        text = open(s.fixture("hand", "map.txt"), encoding="utf-8").read().replace("3:Salt @ 0,3", "3:Salt @ 1,3")
        path = _write(text)
        try:
            code, out, err = s.run_cli("--map", path, "--list", s.fixture("hand", "list.txt"))
        finally:
            os.unlink(path)
        self.assertEqual(code, 2)
        self.assertIn("walkable cell", err)


if __name__ == "__main__":
    unittest.main()
