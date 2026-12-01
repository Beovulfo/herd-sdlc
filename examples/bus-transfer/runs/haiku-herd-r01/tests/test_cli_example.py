"""C6: end-to-end CLI on the documented text format with the exact output layout."""

import unittest

from tests import support as S

EXAMPLE = """# stops
stop A Alpha
stop B Beta
stop C Gamma
stop D Delta
# trips
trip R1 A@08:00 B@08:10
trip R2 B@08:12 C@08:30
trip R3 B@08:13 C@08:40
trip R4 A@08:05 D@08:20 C@09:00
"""

EXPECTED = """Arrive C at 08:40
Take R1 from A at 08:00 to B at 08:10
Change at B
Take R3 from B at 08:13 to C at 08:40
"""


class CliExampleTest(unittest.TestCase):
    def test_example_output_exact(self):
        result = S.run_cli_text(EXAMPLE, "A", "C", "08:00")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, EXPECTED)

    def test_output_is_unchanged_by_stop_name_lookup(self):
        result = S.run_cli_text(EXAMPLE, "Alpha", "Gamma", "08:00")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, EXPECTED)


if __name__ == "__main__":
    unittest.main()
