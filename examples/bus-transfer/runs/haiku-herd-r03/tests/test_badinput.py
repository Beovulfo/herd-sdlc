"""Bad input at every entry point ends in one clear message and exit 1, never a traceback."""

import os
import tempfile
import unittest

from tests.helpers import ROOT, run_cli

TWO_BUS = ROOT / "tests" / "data" / "two-bus.json"


def write(directory, name, text):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


class TestBadInput(unittest.TestCase):
    def assertClean(self, result):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)

    def test_file_problems(self):
        with tempfile.TemporaryDirectory() as directory:
            empty = write(directory, "empty.json", "")
            broken = write(directory, "broken.json", "{not json")
            as_list = write(directory, "list.json", "[1, 2]")
            binary = os.path.join(directory, "binary.json")
            with open(binary, "wb") as handle:
                handle.write(b"\xff\xfe\x00")
            for path in [os.path.join(directory, "missing.json"), directory,
                         empty, broken, as_list, binary]:
                with self.subTest(path=path):
                    self.assertClean(run_cli(path, "A", "C", "08:00"))

    def test_query_problems(self):
        self.assertClean(run_cli(TWO_BUS, "A", "C", "25:99"))
        self.assertClean(run_cli(TWO_BUS, "A", "C", "abc"))
        self.assertClean(run_cli(TWO_BUS, "A", "Nowhere", "08:00"))
        self.assertClean(run_cli(TWO_BUS, "A", "C", "08:00", "--min-transfer", "-1"))

    def test_empty_network(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write(directory, "empty-network.json", '{"stops": [], "routes": []}')
            self.assertClean(run_cli(path, "A", "B", "08:00"))

    def test_missing_arguments(self):
        result = run_cli(TWO_BUS, "A")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
