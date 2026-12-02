import unittest

from tests.support import run_cli

# Own writer: builds the same store in several readings a person could take the
# human's words to mean. It calls no routeopt code.

MAP_ROWS = ["#######", "S.....E", "#######"]
PRODUCTS = [("1", "red apples", 1, 4), ("2", "bread", 1, 1), ("3", "eggs", 1, 5)]
LIST = [("1", "red apples"), ("2", "bread"), ("3", "eggs")]


def store_text(header, ending, list_in_store=True, list_style="lines", names=True):
    eol = ending
    lines = ["MAP", *MAP_ROWS, "PRODUCTS"]
    if header:
        lines.append("id:short-name:row:col")
    lines += [f"{pid}:{name}:{r}:{c}" for pid, name, r, c in PRODUCTS]
    if list_in_store:
        lines.append("LIST")
        if list_style == "lines":
            lines += [f"{pid}:{name}" if names else pid for pid, name in LIST]
        else:
            lines.append(", ".join(f"{pid}:{name}" if names else pid for pid, name in LIST))
    return eol.join(lines) + eol


def list_text(ending, names=True, style="lines"):
    items = [f"{pid}:{name}" if names else pid for pid, name in LIST]
    if style == "lines":
        return ending.join(items) + ending
    return ", ".join(items) + ending


class ReadingsTest(unittest.TestCase):
    def test_every_reading_gives_the_same_answer(self):
        canonical = run_cli(store_text(False, "\n"))
        self.assertEqual(canonical.returncode, 0, canonical.stderr)
        expected = canonical.stdout

        readings = []
        for header in (False, True):
            for ending in ("\n", "\r\n"):
                readings.append(("store, header=%s, ending=%r" % (header, ending),
                                 store_text(header, ending), None))
                readings.append(("store, list as commas, header=%s" % header,
                                 store_text(header, ending, list_style="comma"), None))
                readings.append(("store, ids only, header=%s" % header,
                                 store_text(header, ending, names=False), None))
        readings.append(("separate list file, names", store_text(False, "\n", list_in_store=False),
                         list_text("\n")))
        readings.append(("separate list file, commas", store_text(False, "\n", list_in_store=False),
                         list_text("\n", style="comma")))
        readings.append(("separate list file, ids only", store_text(False, "\n", list_in_store=False),
                         list_text("\n", names=False)))

        for label, text, listing in readings:
            with self.subTest(label):
                result = run_cli(text, list_text=listing)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)

    def test_corridor_example_matches_hand_answer(self):
        from tests.support import CORRIDOR, CORRIDOR_OUT
        result = run_cli(CORRIDOR)
        self.assertEqual(result.stdout.splitlines(), CORRIDOR_OUT)


if __name__ == "__main__":
    unittest.main()
