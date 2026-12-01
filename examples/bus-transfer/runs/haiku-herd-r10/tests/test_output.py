"""C6: stdout has one ride line per bus, then the arrive line; exit 0."""
import re
import unittest

from tests import _gen as g

TEXT = """stop A a
stop B b
stop C c
route R1 A B C
route R2 B D
stop D d
trip T1 R1 08:00 08:10 08:20
trip T2 R2 08:24 08:40
query A D 07:00
"""

RIDE = re.compile(r"^ride \S+ \S+ \d{2}:\d{2} \S+ \d{2}:\d{2}$")
ARRIVE = re.compile(r"^arrive \d{2,}:\d{2}$")


class Output(unittest.TestCase):
    def test_lines_and_exit_code(self):
        path = g.write_tmp(TEXT)
        res = g.run_cli(path)
        self.assertEqual(res.returncode, 0, res.stderr)
        lines = res.stdout.splitlines()
        self.assertEqual(len(lines), 3, lines)
        for line in lines[:-1]:
            self.assertRegex(line, RIDE)
        self.assertRegex(lines[-1], ARRIVE)
        self.assertEqual(lines, ["ride T1 A 08:00 B 08:10", "ride T2 B 08:24 D 08:40", "arrive 08:40"])

    def test_start_equal_destination_prints_only_arrive(self):
        path = g.write_tmp(TEXT.replace("query A D 07:00", "query B B 07:30"))
        res = g.run_cli(path)
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout, "arrive 07:30\n")

    def test_stdout_is_empty_on_failure(self):
        path = g.write_tmp(TEXT.replace("query A D 07:00", "query A D 09:00"))
        res = g.run_cli(path)
        self.assertEqual(res.stdout, "")
        self.assertEqual(res.returncode, 3)


if __name__ == "__main__":
    unittest.main()
