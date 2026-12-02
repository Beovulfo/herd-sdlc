"""Attack: collision. Distinct entries that share a name, value or position both count;
the same identity given twice with different data is refused."""
import unittest

from router.plan import plan_routes
from router.store import InputError, build_store

from . import support as s

HAND_TEXT = open(s.fixture("hand", "map.txt"), encoding="utf-8").read()


class CollisionTests(unittest.TestCase):

    def test_two_ids_on_one_shelf_cell_both_picked(self):
        text = HAND_TEXT.replace("3:Salt @ 0,3", "3:Salt @ 0,3\n5:Bread @ 2,2")
        store = build_store(text, "1:Milk\n5:Bread\n")
        opt, _ = plan_routes(store)
        picked = sorted(p.id for p, _ in opt.picks)
        self.assertEqual(picked, ["1", "5"])

    def test_two_ids_sharing_a_name_both_counted(self):
        text = HAND_TEXT.replace("3:Salt @ 0,3", "3:Salt @ 0,3\n5:Milk @ 2,4")
        store = build_store(text, "1:Milk\n5:Milk\n")
        self.assertEqual(store.requested, ["1", "5"])
        opt, _ = plan_routes(store)
        self.assertEqual(sorted(p.id for p, _ in opt.picks), ["1", "5"])

    def test_exact_duplicate_line_accepted_once(self):
        text = HAND_TEXT.replace("1:Milk @ 2,2", "1:Milk @ 2,2\n1:Milk @ 2,2")
        store = build_store(text)
        self.assertEqual(store.requested, ["2", "1", "3"])

    def test_same_id_with_different_data_is_refused(self):
        code, out, err = s.run_cli(
            "--map", s.fixture("bad", "contradiction.txt"), "--list", s.fixture("bad", "list_ok.txt"))
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", err)
        self.assertIn("given twice", err)

    def test_contradiction_refused_through_the_store_api(self):
        with self.assertRaises(InputError):
            build_store(open(s.fixture("bad", "contradiction.txt"), encoding="utf-8").read(), "1:Milk\n")


if __name__ == "__main__":
    unittest.main()
