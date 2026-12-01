"""C2: a change needs at least a few minutes (default 3, exactly 3 accepted)."""

import os
import tempfile
import unittest

from tests.helpers import Net, cli, net_text


def _write(d, net):
    path = os.path.join(d, "net.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(net_text(net))
    return path


# R1 arrives at B at 08:10. R2 leaves B at the given minute (gap = minute - 08:10).
# R3 is a direct bus that arrives at D at 09:00.
def _network(second_dep):
    return Net(["A", "B", "D"],
               {"R1": ["A", "B"], "R2": ["B", "D"], "R3": ["A", "D"]},
               [("R1", [480, 490]), ("R2", [second_dep, second_dep + 18]),
                ("R3", [480, 540])])


class TestTransfer(unittest.TestCase):
    def test_two_minute_gap_refused_default_then_accepted_with_min_change_2(self):
        with tempfile.TemporaryDirectory() as d:
            path = _write(d, _network(492))  # leaves B at 08:12, 2 minutes after R1 reaches B
            code, out, err = cli(path, "--from", "A", "--to", "D", "--depart", "08:00")
            self.assertEqual(code, 0, err)
            self.assertEqual(out, "arrive 09:00\nride R3 A 08:00 -> D 09:00\n")
            code, out, err = cli(path, "--from", "A", "--to", "D", "--depart", "08:00",
                                 "--min-change", "2")
            self.assertEqual(code, 0, err)
            self.assertEqual(out, "arrive 08:30\nride R1 A 08:00 -> B 08:10\n"
                                  "ride R2 B 08:12 -> D 08:30\n")

    def test_exactly_three_minutes_is_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            path = _write(d, _network(493))  # leaves B at 08:13, 3 minutes after 08:10
            code, out, err = cli(path, "--from", "A", "--to", "D", "--depart", "08:00")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 08:31\nride R1 A 08:00 -> B 08:10\n"
                              "ride R2 B 08:13 -> D 08:31\n")

    def test_min_change_zero_allows_same_minute_change(self):
        with tempfile.TemporaryDirectory() as d:
            path = _write(d, _network(490))  # leaves B at 08:10, the minute R1 arrives
            code, out, err = cli(path, "--from", "A", "--to", "D", "--depart", "08:00",
                                 "--min-change", "0")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 08:28\nride R1 A 08:00 -> B 08:10\n"
                              "ride R2 B 08:10 -> D 08:28\n")

    def test_staying_on_one_trip_needs_no_change_time(self):
        net = Net(["A", "B", "C"], {"R": ["A", "B", "C"]}, [("R", [480, 482, 490])])
        with tempfile.TemporaryDirectory() as d:
            path = _write(d, net)
            code, out, err = cli(path, "--from", "A", "--to", "C", "--depart", "08:00",
                                 "--min-change", "10")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 08:10\nride R A 08:00 -> C 08:10\n")

    def test_boarding_at_start_needs_no_change_time(self):
        net = Net(["A", "B"], {"R": ["A", "B"]}, [("R", [480, 490])])
        with tempfile.TemporaryDirectory() as d:
            path = _write(d, net)
            code, out, err = cli(path, "--from", "A", "--to", "B", "--depart", "08:00",
                                 "--min-change", "10")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 08:10\nride R A 08:00 -> B 08:10\n")


if __name__ == "__main__":
    unittest.main()
