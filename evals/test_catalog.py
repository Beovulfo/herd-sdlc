"""docs/eval-cases.md lists every case of the datasets (evals/catalog.py writes it)."""
import json
import unittest

from evals import catalog
from evals.registry import load_evals


class TestCatalog(unittest.TestCase):
    def test_every_case_is_listed(self):
        # Sizes need the fix commits, which a shallow CI clone lacks, so this checks the ids, not the whole file.
        text = catalog.OUT.read_text(encoding="utf-8")
        ids = [e["id"] for e in json.loads((catalog.HISTORY / "instances.json").read_text())]
        ids += [e["id"] for e in json.loads((catalog.UI / "instances.json").read_text())]
        ids += list(load_evals(catalog.HERE))
        ids += [r["id"] for r in json.loads((catalog.HERE / "real_user.json").read_text())]
        missing = [i for i in ids if f"| {i} |" not in text]
        self.assertEqual(missing, [], "run python3 evals/catalog.py")

    def test_new_step_evals_exist(self):
        self.assertLessEqual(catalog.NEW_STEP_EVALS, set(load_evals(catalog.HERE)))


if __name__ == "__main__":
    unittest.main()
