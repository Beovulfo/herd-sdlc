"""C5: a missing, malformed or unreachable input gives one stderr message, exit non-zero, no traceback."""
import os
import tempfile
import unittest

from . import support as s

HAND = s.fixture("hand", "map.txt")
HAND_TEXT = open(HAND, encoding="utf-8").read()


def _tmp(text):
    handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
    handle.write(text)
    handle.close()
    return handle.name


class ErrorTests(unittest.TestCase):

    def _refused(self, map_path, list_path=None):
        args = ["--map", map_path]
        if list_path is not None:
            args += ["--list", list_path]
        code, out, err = s.run_cli(*args)
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "", "a refused run must print no route")
        self.assertNotIn("Traceback", err)
        lines = [line for line in err.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1, "expected one message, got %r" % err)
        self.assertTrue(lines[0].startswith("error: "), lines[0])
        return lines[0]

    def test_missing_map(self):
        self._refused("/nonexistent/map.txt", s.fixture("hand", "list.txt"))

    def test_missing_list(self):
        self._refused(HAND, "/nonexistent/list.txt")

    def test_no_list_anywhere(self):
        text = HAND_TEXT.split("LIST")[0]
        path = _tmp(text)
        try:
            self._refused(path)
        finally:
            os.unlink(path)

    def test_malformed_map_ragged_row(self):
        path = _tmp(HAND_TEXT.replace("#.###.#", "#.###.##"))
        try:
            self._refused(path, s.fixture("hand", "list.txt"))
        finally:
            os.unlink(path)

    def test_malformed_map_no_station(self):
        path = _tmp(HAND_TEXT.replace("S.....#", "......#"))
        try:
            self._refused(path, s.fixture("hand", "list.txt"))
        finally:
            os.unlink(path)

    def test_malformed_map_two_stations(self):
        path = _tmp(HAND_TEXT.replace("#.###.#", "S.###.#"))
        try:
            self._refused(path, s.fixture("hand", "list.txt"))
        finally:
            os.unlink(path)

    def test_malformed_map_unknown_character(self):
        path = _tmp(HAND_TEXT.replace("#.###.#", "#x###.#"))
        try:
            self._refused(path, s.fixture("hand", "list.txt"))
        finally:
            os.unlink(path)

    def test_malformed_product_line(self):
        path = _tmp(HAND_TEXT.replace("1:Milk @ 2,2", "1 Milk 2 2"))
        try:
            self._refused(path, s.fixture("hand", "list.txt"))
        finally:
            os.unlink(path)

    def test_product_outside_grid(self):
        path = _tmp(HAND_TEXT.replace("1:Milk @ 2,2", "1:Milk @ 9,9"))
        try:
            self._refused(path, s.fixture("hand", "list.txt"))
        finally:
            os.unlink(path)

    def test_malformed_list_line(self):
        path = _tmp("1:Milk\nEggs\n")
        try:
            self._refused(HAND, path)
        finally:
            os.unlink(path)

    def test_list_id_not_in_map(self):
        path = _tmp("1:Milk\n9:Ghost\n")
        try:
            self._refused(HAND, path)
        finally:
            os.unlink(path)

    def test_list_name_does_not_match_map(self):
        path = _tmp("1:Butter\n")
        try:
            self._refused(HAND, path)
        finally:
            os.unlink(path)

    def test_requested_unreachable_product(self):
        self._refused(s.fixture("bad", "unreachable.txt"), s.fixture("bad", "list_unreachable.txt"))

    def test_binary_file_is_refused(self):
        handle = tempfile.NamedTemporaryFile("wb", suffix=".bin", delete=False)
        handle.write(b"\xff\xfe\x00\x81\x82")
        handle.close()
        try:
            self._refused(handle.name, s.fixture("hand", "list.txt"))
        finally:
            os.unlink(handle.name)


if __name__ == "__main__":
    unittest.main()
