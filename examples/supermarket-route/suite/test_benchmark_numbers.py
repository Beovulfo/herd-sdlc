"""Check that SUITE.md's supermarket table equals what examples/suite/report.py computes from arms/*.json.

Run: python3 examples/supermarket-route/suite/test_benchmark_numbers.py
"""
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPORT = HERE.parents[1] / "suite" / "report.py"
SUITE = HERE.parents[1] / "SUITE.md"
RUNS = {"haiku-herd": 10, "haiku-plain": 7, "sonnet-plain": 4}


def table_rows(text):
    rows = []
    for ln in text.splitlines():
        if ln.startswith("|"):
            rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
        elif rows:
            break
    return rows


class SupermarketNumbers(unittest.TestCase):
    def test_table_matches_report(self):
        arms = sorted((HERE / "arms").glob("*.json"))
        self.assertEqual(len(arms), 3)
        out = subprocess.run([sys.executable, str(REPORT), *map(str, arms)],
                             capture_output=True, text=True, check=True).stdout
        doc = SUITE.read_text()
        sm = doc[doc.index("## supermarket-route"):]
        self.assertEqual(table_rows(sm[sm.index("| Arm |"):]), table_rows(out))

    def test_every_run_has_adapter_and_results(self):
        for arm, n in RUNS.items():
            for i in range(1, n + 1):
                name = f"{arm}-r{i:02d}"
                self.assertTrue((HERE / "runs" / name).is_dir(), name)
                self.assertTrue((HERE / "adapters" / f"{name}.py").is_file(), name)
                self.assertTrue((HERE / "results" / f"{name}.txt").is_file(), name)
        self.assertFalse(re.search(r"/private/var|/Users/", "".join(
            p.read_text(errors="ignore") for p in (HERE / "results").glob("*.txt"))))


if __name__ == "__main__":
    unittest.main()
