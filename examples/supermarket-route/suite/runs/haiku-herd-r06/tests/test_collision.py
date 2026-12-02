"""Attack: collision. Distinct entries that share a name or cell are all counted;
input that contradicts itself is refused."""
import os
import unittest

from tests import gen


class CollisionTest(unittest.TestCase):
    def test_two_products_same_name_same_cell_both_count(self):
        text = ("MAP\nS..\n...\nPRODUCTS\n101:bread@0,2\n102:bread@0,2\n"
                "LIST\n101:bread\n102:bread\n")
        code, out, err, _ = gen.run_cli(gen.save(text), "--trace")
        self.assertEqual(code, 0, err)
        s = gen.summary(out)
        self.assertEqual(s["list_time"], 4 + 2)  # 2 moves out, 2 back, 2 picks
        picks = [x for x in gen.parse_trace(out) if x["route"] == "list-order" and x["kind"] == "pick"]
        self.assertEqual(sorted(p["pid"] for p in picks), ["101", "102"])
        self.assertTrue(all((p["r"], p["c"]) == (0, 2) for p in picks))

    def test_same_name_different_cells_both_count(self):
        text = ("MAP\nS..\n...\n...\nPRODUCTS\n101:milk@0,2\n102:milk@2,0\n"
                "LIST\n101:milk\n102:milk\n")
        code, out, err, _ = gen.run_cli(gen.save(text))
        self.assertEqual(code, 0, err)
        s = gen.summary(out)
        self.assertEqual(s["list_distance"], 8)  # S->(0,2) 2, ->(2,0) 4, ->S 2
        self.assertEqual(s["list_time"], 10)     # plus 2 picks

    def test_same_product_line_given_twice_is_one_entry(self):
        text = "MAP\nS..\nPRODUCTS\n101:bread@0,2\n101:bread@0,2\nLIST\n101:bread\n"
        code, out, err, _ = gen.run_cli(gen.save(text))
        self.assertEqual(code, 0, err)
        self.assertEqual(gen.summary(out)["list_time"], 2 + 2 + 1)

    def test_same_id_different_data_is_refused(self):
        code, out, err, _ = gen.run_cli(os.path.join(gen.FIXTURES, "dup_id.txt"))
        self.assertEqual(code, 1)
        self.assertIn("101", err)
        self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
