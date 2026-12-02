"""The harder SWE-bench leg: numbers in examples/SUITE.md must match results/hard-0.18.1.json.

  cd examples/swe-verified && python3 -m unittest test_hard_results
"""
import json
import re
import statistics
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "hard-0.18.1.json"
SUITE = HERE.parent / "SUITE.md"
HEADING = "## Harder bug fixes (7 instances, 3 runs per arm)"
FIELDS = ("name", "instance", "arm", "subtype", "usd", "min", "herd_used", "result", "audit")


def section():
    text = SUITE.read_text()
    assert HEADING in text, "SUITE.md lacks the harder bug fixes heading"
    return text.split(HEADING, 1)[1].split("\n## ", 1)[0]


def rows():
    return json.loads(RESULTS.read_text())


def resolved(row):
    return "resolved=yes" in row["result"]


def mean_sd(values):
    return f"{statistics.mean(values):.3f} ± {statistics.stdev(values):.3f}"


def mean_sd1(values):
    return f"{statistics.mean(values):.1f} ± {statistics.stdev(values):.1f}"


class TestHardResults(unittest.TestCase):
    def test_rows_shape(self):
        r = rows()
        self.assertEqual(len(r), 42)
        for row in r:
            self.assertEqual(tuple(row), FIELDS)
        self.assertEqual(len({row["name"] for row in r}), 42)
        self.assertEqual(len({row["instance"] for row in r}), 7)
        for arm in ("herd", "plain"):
            for inst in {row["instance"] for row in r}:
                self.assertEqual(sum(1 for x in r if x["arm"] == arm and x["instance"] == inst), 3)

    def test_per_instance_table(self):
        sec = section()
        r = rows()
        for inst in sorted({row["instance"] for row in r}):
            herd = sum(resolved(x) for x in r if x["instance"] == inst and x["arm"] == "herd")
            plain = sum(resolved(x) for x in r if x["instance"] == inst and x["arm"] == "plain")
            short = inst.replace("pytest-dev__", "")
            m = re.search(rf"\|\s*{re.escape(short)}\s*\|\s*(\d) of 3\s*\|\s*(\d) of 3\s*\|", sec)
            self.assertIsNotNone(m, short)
            self.assertEqual((int(m.group(1)), int(m.group(2))), (herd, plain), short)

    def test_summary_numbers(self):
        sec = section()
        r = rows()
        for arm in ("herd", "plain"):
            per_run = [sum(resolved(x) for x in r if x["arm"] == arm and x["name"].endswith(f"r{k:02d}"))
                       for k in (1, 2, 3)]
            self.assertEqual(sum(per_run), sum(resolved(x) for x in r if x["arm"] == arm))
            self.assertIn(mean_sd1(per_run), sec)
            self.assertIn(mean_sd([x["usd"] for x in r if x["arm"] == arm]), sec)
            self.assertIn(mean_sd1([x["min"] for x in r if x["arm"] == arm]), sec)

    def test_notes(self):
        sec = section()
        r = rows()
        self.assertIn("hard-0.18.1.json", sec)
        failed = [x for x in r if not resolved(x)]
        self.assertEqual({x["instance"] for x in failed}, {"pytest-dev__pytest-5840"})
        self.assertEqual(len(failed), 6)
        self.assertIn("pytest-5840 failed in all 6 runs", sec)
        for x in r:
            m = re.match(r"leak audit: (clean|(\d+) findings \((\d+) blocked\))$", x["audit"])
            self.assertIsNotNone(m, x["audit"])
            if m.group(2):
                self.assertEqual(m.group(2), m.group(3))
        self.assertIn("sandbox-blocked", sec)


SONNET = HERE / "results" / "hard-sonnet-5840.json"


def sonnet_rows():
    return json.loads(SONNET.read_text())


class TestSonnetResults(unittest.TestCase):
    def test_rows(self):
        r = sonnet_rows()
        self.assertEqual(len(r), 3)
        self.assertEqual({x["instance"] for x in r}, {"pytest-dev__pytest-5840"})
        self.assertEqual({x["model"] for x in r}, {"claude-sonnet-5-5"})
        self.assertEqual({x["arm"] for x in r}, {"plain"})
        self.assertEqual(len({x["name"] for x in r}), 3)
        self.assertTrue(all(resolved(x) for x in r))
        for x in r:
            self.assertRegex(x["audit"], r"^leak audit: (clean|\d+ findings \(\d+ blocked\))$")

    def test_bad_rows_are_caught(self):
        r = sonnet_rows()
        bad = dict(r[0], result=r[0]["result"].replace("resolved=yes", "resolved=no"))
        self.assertFalse(resolved(bad))
        self.assertFalse(resolved({"result": ""}))

    def test_suite_says_it(self):
        sec = section()
        r = sonnet_rows()
        self.assertIn("hard-sonnet-5840.json", sec)
        self.assertIn(f"{sum(resolved(x) for x in r)} of {len(r)} runs", sec)
        self.assertIn(f"${statistics.mean(x['usd'] for x in r):.2f} per run", sec)
        self.assertIn("plain Sonnet", sec)


if __name__ == "__main__":
    unittest.main()
