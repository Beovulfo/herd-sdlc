"""Attack: other-reading. Each reading of each input (task.toml [[inputs]]) is served by the
program itself, and the readings of the same basket give the same answer.

Readings, generated here without project code:
- map: products on a shelf cell (#) and on a floor cell; spaces, CRLF line ends,
  blank lines and several products in the same cell;
- list: id:short name, id only, a repeated id, several entries on one line separated by commas.
"""
import random
import unittest

from tests import gen


def base_case(seed):
    """An aisle store with three products on shelf cells and three on floor cells."""
    rng = random.Random(seed)
    rows = gen.make_rows("aisles", 9, 11, rng)
    reach = gen.reachable(rows, gen.start_of(rows))
    cells = gen.candidate_cells(rows, reach)
    shelf = [c for c in cells if rows[c[0]][c[1]] == "#"]
    floor = [c for c in cells if rows[c[0]][c[1]] == "."]
    chosen = rng.sample(shelf, 3) + rng.sample(floor, 3)
    products = [(str(100 + i), f"{gen.NAMES[i]}{i}", cell) for i, cell in enumerate(chosen)]
    requested = [pid for pid, _, _ in products]
    return rows, products, requested


class ReadingsTest(unittest.TestCase):
    def run_text(self, text, *extra):
        code, out, err, _ = gen.run_cli(gen.save(text), *extra)
        self.assertEqual(code, 0, f"stderr={err!r}")
        return out

    def test_shelf_and_floor_placements_are_both_served(self):
        rows, products, requested = base_case(31)
        shelf = [cell for _, _, cell in products if rows[cell[0]][cell[1]] == "#"]
        self.assertTrue(shelf, "the case needs a product on a shelf cell")
        out = self.run_text(gen.store_text(rows, products, requested))
        gen.summary(out)
        # The same store with one product moved to the floor cell next to it.
        rows2 = [list(r) for r in rows]
        pid, name, (r, c) = products[0]
        for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < len(rows) and 0 <= nc < len(rows[0]) and rows[nr][nc] == ".":
                moved = [(pid, name, (nr, nc))] + products[1:]
                out2 = self.run_text(gen.store_text(rows, moved, requested))
                gen.summary(out2)
                break

    def test_spaces_crlf_blank_lines_and_shared_cells(self):
        rows, products, requested = base_case(32)
        plain = self.run_text(gen.store_text(rows, products, requested))
        messy_lines = ["MAP", *rows, "", "PRODUCTS"]
        for pid, name, (r, c) in products:
            messy_lines += [f"  {pid} : {name}   @ {r} , {c}  ", ""]
        messy_lines += ["", "LIST"]
        messy_lines += [f"   {pid}:{name}  " for pid, name, _ in products]
        messy = "\r\n".join(messy_lines) + "\r\n"
        self.assertEqual(self.run_text(messy), plain)

    def test_two_products_sharing_a_cell(self):
        rows, products, requested = base_case(33)
        pid, name, cell = products[0]
        extra = (str(900), "extra" + name, cell)
        shared = products + [extra]
        out = self.run_text(gen.store_text(rows, shared, requested + ["900"]), "--trace")
        picks = [s for s in gen.parse_trace(out) if s["route"] == "list-order" and s["kind"] == "pick"]
        self.assertIn("900", [s["pid"] for s in picks])
        self.assertIn(pid, [s["pid"] for s in picks])

    def test_list_as_id_only_matches_id_and_name(self):
        rows, products, requested = base_case(34)
        full = self.run_text(gen.store_text(rows, products, requested))
        head = gen.store_text(rows, products, [])  # ends with the LIST header
        id_only_text = head + "".join(f"{pid}\n" for pid in requested)
        self.assertEqual(self.run_text(id_only_text), full)

    def test_repeated_id_counts_twice_visited_once(self):
        rows, products, requested = base_case(35)
        base = gen.summary(self.run_text(gen.store_text(rows, products, requested)))
        first = requested[0]
        repeated = gen.store_text(rows, products, requested + [first])
        s = gen.summary(self.run_text(repeated))
        self.assertEqual(s["list_time"], base["list_time"] + 1)
        self.assertEqual(s["opt_time"], base["opt_time"] + 1)
        self.assertEqual(s["list_distance"], base["list_distance"])
        self.assertEqual(s["opt_distance"], base["opt_distance"])

    def test_comma_separated_list_line(self):
        rows, products, requested = base_case(36)
        names = {pid: n for pid, n, _ in products}
        separate = self.run_text(gen.store_text(rows, products, requested))
        joined_text = gen.store_text(rows, products, []).replace(
            "LIST\n", "LIST\n" + ", ".join(f"{pid}:{names[pid]}" for pid in requested) + "\n")
        self.assertEqual(self.run_text(joined_text), separate)

    def test_list_given_in_a_separate_file(self):
        rows, products, requested = base_case(37)
        full = self.run_text(gen.store_text(rows, products, requested))
        store_only = "\n".join(["MAP", *rows, "PRODUCTS"]) + "\n" + "\n".join(
            f"{pid}:{name}@{r},{c}" for pid, name, (r, c) in products) + "\n"
        names = {pid: name for pid, name, _ in products}
        list_file = gen.save("LIST\n" + "\n".join(f"{pid}:{names[pid]}" for pid in requested) + "\n")
        out = self.run_text(store_only, "--list", list_file)
        self.assertEqual(out, full)


if __name__ == "__main__":
    unittest.main()
