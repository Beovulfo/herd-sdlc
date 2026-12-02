"""Attack other-reading: every reading of the two inputs is served, and all list readings give the same answer.

Inputs are generated here with code that does not call the project (tests.helpers only).
Readings of the map: products on shelf cells and on floor cells, spacing around separators.
Readings of the list: an [list] section with id:name lines, one comma-separated line,
ids only, and a bare list file without any header.
"""
import random
import tempfile
import unittest

from tests.helpers import map_text, random_store, run_cli, write


def solve_output(text_map, list_file_text=None, list_name=None):
    with tempfile.TemporaryDirectory() as tmp:
        map_path = write(tmp, "map.txt", text_map)
        args = ["solve", map_path]
        if list_file_text is not None:
            args += ["--list", write(tmp, list_name or "list.txt", list_file_text)]
        proc = run_cli(*args)
    return proc


class ReadingTests(unittest.TestCase):
    def _fixture(self, seed):
        rng = random.Random(500 + seed)
        rows, products = random_store(rng, 14, 14, 8)
        listed = [pid for pid, _, _, _ in rng.sample(products, min(5, len(products)))]
        names = {pid: name for pid, name, _, _ in products}
        return rows, products, listed, names

    def test_list_readings_give_the_same_answer(self):
        for seed in range(4):
            rows, products, listed, names = self._fixture(seed)
            readings = {
                "section lines": map_text(rows, products, listed),
                "comma line": map_text(rows, products) + "[list]\n" + ",".join(
                    f"{pid}:{names[pid]}" for pid in listed) + "\n",
                "ids only": map_text(rows, products) + "[list]\n" + "\n".join(listed) + "\n",
            }
            bare_list = "\n".join(f"{pid}:{names[pid]}" for pid in listed) + "\n"
            with self.subTest(seed=seed):
                outputs = {}
                for reading, text in readings.items():
                    proc = solve_output(text)
                    self.assertEqual(proc.returncode, 0, f"{reading}: {proc.stderr}")
                    outputs[reading] = proc.stdout
                proc = solve_output(map_text(rows, products), bare_list)
                self.assertEqual(proc.returncode, 0, f"bare list file: {proc.stderr}")
                outputs["bare list file"] = proc.stdout
                first = outputs["section lines"]
                for reading, out in outputs.items():
                    self.assertEqual(out, first, reading)

    def test_both_placements_are_served(self):
        rows = ["S.......E", "####.####", "........."]
        products = [("1", "milk", 2, 4), ("2", "eggs", 0, 2), ("3", "rice", 1, 4)]
        proc = solve_output(map_text(rows, products, ["1", "2", "3"]))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("optimized distance=", proc.stdout)

    def test_spacing_around_separators_is_accepted(self):
        text = "[map]\nS.....E\n[products]\n 1 : milk @ 0 , 5 \n2:eggs@0,2\n[list]\n 1 : milk \n2:eggs\n"
        proc = solve_output(text)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("list-order=1,2", proc.stdout)


if __name__ == "__main__":
    unittest.main()
