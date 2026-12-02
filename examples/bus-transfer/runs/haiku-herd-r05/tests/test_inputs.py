"""C6: every reading of the inputs gives the same output: feed folder or bundle, stop id or name, 24h or 12h time."""

import os
import tempfile
import unittest

from tests.support import cli, model, write_feed_dir, bundle_text

STOPS = {"A": "Alpha Square", "B": "Bridge Street", "C": "Chapel Lane", "D": "Depot Road"}
TRIPS = [
    ("T1", "R1", "ALL", [("A", 8 * 3600 + 300, 8 * 3600 + 300), ("B", 8 * 3600 + 1800, 8 * 3600 + 1800)]),
    ("T3", "R2", "ALL", [("B", 8 * 3600 + 2400, 8 * 3600 + 2400), ("D", 9 * 3600 + 1800, 9 * 3600 + 1800)]),
]


def write_bundle(text):
    d = tempfile.mkdtemp()
    path = os.path.join(d, "net.in")
    with open(path, "w") as f:
        f.write(text)
    return path


class TestInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = model(STOPS, TRIPS)
        cls.bundle = write_bundle(bundle_text(cls.m, "A", "D", 8 * 3600))
        cls.folder = write_feed_dir(cls.m, tempfile.mkdtemp())
        cls.want = cli(cls.bundle)
        assert cls.want.returncode == 0, cls.want.stderr

    def test_bundle_output_has_the_contract_shape(self):
        lines = self.want.stdout.strip().split("\n")
        self.assertTrue(lines[0].startswith("ARRIVE "))
        self.assertTrue(lines[1].startswith("LEG "))
        self.assertTrue(lines[2].startswith("CHANGE "))
        self.assertTrue(lines[3].startswith("LEG "))
        self.assertEqual(len(lines), 4)

    def test_feed_folder_gives_the_same_output(self):
        r = cli("--feed", self.folder, "--from", "A", "--to", "D", "--depart", "08:00")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, self.want.stdout)

    def test_stop_names_work_in_any_case(self):
        r = cli("--feed", self.folder, "--from", "alpha SQUARE", "--to", "depot road", "--depart", "8:00am")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, self.want.stdout)

    def test_time_readings_are_the_same(self):
        for depart in ("08:00", "08:00:00", "8:00am", "8:00 AM", "08:00 a.m."):
            with self.subTest(depart=depart):
                r = cli("--feed", self.folder, "--from", "A", "--to", "D", "--depart", depart)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout, self.want.stdout)

    def test_twelve_hour_clock_noon_and_midnight(self):
        # 12:00am is midnight: the first bus is at 08:05, so the same journey is found
        r = cli("--feed", self.folder, "--from", "A", "--to", "D", "--depart", "12:00am")
        self.assertEqual(r.stdout, self.want.stdout, r.stderr)
        # 12:00pm is noon: every bus has gone, so no journey
        r = cli("--feed", self.folder, "--from", "A", "--to", "D", "--depart", "12:00pm")
        self.assertEqual(r.returncode, 3, r.stderr)

    def test_flags_fill_in_or_override_the_bundle_query(self):
        r = cli(self.bundle, "--depart", "08:00")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, self.want.stdout)


if __name__ == "__main__":
    unittest.main()
