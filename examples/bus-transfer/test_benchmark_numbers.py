"""Check that BENCHMARK.md's table equals what examples/suite/report.py computes from arms/*.json.

Run: python3 examples/bus-transfer/test_benchmark_numbers.py
"""
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPORT = HERE.parent / "suite" / "report.py"


def table_rows(text):
    """The rows of the first Markdown table in text, as lists of cells."""
    rows = []
    for ln in text.splitlines():
        if ln.startswith("|"):
            rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
        elif rows:
            break
    return rows


class BenchmarkNumbers(unittest.TestCase):
    def test_table_matches_report(self):
        arms = sorted((HERE / "arms").glob("*.json"))
        self.assertEqual(len(arms), 3)
        out = subprocess.run([sys.executable, str(REPORT), *map(str, arms)],
                             capture_output=True, text=True, check=True).stdout
        expected = table_rows(out)
        doc = (HERE / "BENCHMARK.md").read_text()
        start = doc.index("| Arm |")
        published = table_rows(doc[start:])
        self.assertEqual(len(published), len(expected))
        self.assertEqual(published, expected)
        for row in published[2:]:
            self.assertTrue(re.search(r"\d", " ".join(row)))

    def test_every_run_has_adapter_and_results(self):
        runs = sorted(p.name for p in (HERE / "runs").iterdir() if p.is_dir())
        self.assertEqual(len(runs), 30)
        for name in runs:
            self.assertTrue((HERE / "adapters" / f"{name}.py").is_file(), name)
            self.assertTrue((HERE / "results" / f"{name}.txt").is_file(), name)
            self.assertTrue((HERE / "results" / f"{name}.probe.txt").is_file(), name)


if __name__ == "__main__":
    unittest.main()
