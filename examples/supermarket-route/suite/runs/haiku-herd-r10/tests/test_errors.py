"""C5: bad, missing, contradictory or unreachable input gives one stderr line, a non-zero
exit, and no traceback."""

import json
import os
import tempfile
import unittest

from tests.helpers import DATA, cli, write

GOOD_MAP = {"grid": ["....."], "start": [0, 0],
            "products": [{"id": "1", "name": "milk", "x": 4, "y": 0},
                         {"id": "2", "name": "eggs", "x": 2, "y": 0}]}


class ErrorTest(unittest.TestCase):
    def assert_refused(self, result):
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(len([l for l in result.stderr.splitlines() if l.strip()]), 1, result.stderr)

    def test_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            def m(name, data):
                return write(tmp, name, data)
            ok_list = write(tmp, "ok.txt", "1:milk,2:eggs")
            cases = {
                "missing map": cli("optimize", "--map", os.path.join(tmp, "nope.json"), "--items", "1:milk"),
                "invalid json": cli("optimize", "--map", write(tmp, "bad.json", "{not json"), "--items", "1:milk"),
                "ragged grid": cli("optimize", "--map", m("r.json", {"grid": ["...", ".."], "start": [0, 0]}), "--items", "1:milk"),
                "unknown character": cli("optimize", "--map", m("c.json", {"grid": ["..x"], "start": [0, 0]}), "--items", "1:milk"),
                "blocked start": cli("optimize", "--map", m("s.json", {"grid": ["#.."], "start": [0, 0]}), "--items", "1:milk"),
                "product outside grid": cli("optimize", "--map", m("o.json", dict(GOOD_MAP, products=[{"id": "1", "name": "milk", "x": 9, "y": 0}])), "--items", "1:milk"),
                "unknown product id": cli("optimize", "--map", m("g.json", GOOD_MAP), "--items", "9:ghost"),
                "wrong name in list": cli("optimize", "--map", m("n.json", GOOD_MAP), "--items", "1:bread"),
                "empty list": cli("optimize", "--map", m("e.json", GOOD_MAP), "--list", write(tmp, "empty.txt", "\n  \n")),
                "missing list file": cli("optimize", "--map", m("f.json", GOOD_MAP), "--list", os.path.join(tmp, "none.txt")),
                "unreachable product": cli("optimize", "--map", os.path.join(DATA, "unreachable.json"), "--items", "1:milk"),
                "duplicate id": cli("optimize", "--map", os.path.join(DATA, "dup_conflict.json"), "--items", "1:milk"),
                "zero speed": cli("optimize", "--map", m("z.json", GOOD_MAP), "--items", "1:milk", "--speed", "0"),
            }
            for label, result in cases.items():
                with self.subTest(label):
                    self.assert_refused(result)
            self.assertEqual(cli("optimize", "--map", m("ok.json", GOOD_MAP), "--list", ok_list).returncode, 0)


if __name__ == "__main__":
    unittest.main()
