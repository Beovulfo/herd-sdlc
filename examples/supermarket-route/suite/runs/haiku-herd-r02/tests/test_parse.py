import unittest

from routeopt.model import RouteError, parse_store

from tests.support import CORRIDOR

SAMPLE = CORRIDOR.replace("2:bread:1:1", "2:bread:1:1")


class ParseTest(unittest.TestCase):
    def test_products_are_localised_by_id(self):
        store, items = parse_store(SAMPLE)
        self.assertEqual(store.products["1"].name, "milk")
        self.assertEqual((store.products["1"].row, store.products["1"].col), (1, 4))
        self.assertEqual(store.start, (1, 0))
        self.assertEqual(store.end, (1, 6))
        self.assertEqual([i.pid for i in items], ["1", "2", "3"])

    def test_product_header_line_is_optional(self):
        text = SAMPLE.replace("PRODUCTS\n", "PRODUCTS\nid:name:row:col\n")
        store, _ = parse_store(text)
        self.assertEqual(len(store.products), 3)

    def test_list_accepts_commas_names_with_spaces_and_crlf(self):
        text = SAMPLE.replace("1:milk:1:4", "1:red apples:1:4")
        text = text.replace("1:milk\n2:bread\n3:eggs\n", "1:red apples, 2, 3:eggs\n")
        text = text.replace("\n", "\r\n")
        store, items = parse_store(text)
        self.assertEqual(store.products["1"].name, "red apples")
        self.assertEqual([(i.pid, i.name) for i in items],
                         [("1", "red apples"), ("2", None), ("3", "eggs")])

    def test_list_file_replaces_list_section(self):
        store, items = parse_store(SAMPLE, list_text="3:eggs\n1:milk\n")
        self.assertEqual([i.pid for i in items], ["3", "1"])

    def test_bad_cell_is_refused(self):
        with self.assertRaises(RouteError):
            parse_store(SAMPLE.replace("2:bread:1:1", "2:bread:1:x"))


if __name__ == "__main__":
    unittest.main()
