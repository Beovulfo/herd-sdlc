"""bad-input: every entry point fails with one clear message, exit 1, never a traceback."""

import os
import shutil
import tempfile
import unittest

from tests.support import ROOT, bundle_text, cli, model, write_feed_dir

STOPS = {"A": "Alpha", "B": "Bravo"}
TRIPS = [("T1", "R1", "ALL", [("A", 28800, 28800), ("B", 29400, 29400)])]
GOOD = ["--from", "A", "--to", "B", "--depart", "08:00"]


def folder():
    return write_feed_dir(model(STOPS, TRIPS), tempfile.mkdtemp())


def edit(path, name, fn):
    p = os.path.join(path, name)
    with open(p, encoding="utf-8") as f:
        text = f.read()
    with open(p, "w", encoding="utf-8") as f:
        f.write(fn(text))


class TestBadInput(unittest.TestCase):
    def assertBad(self, r):
        self.assertEqual(r.returncode, 1, f"exit {r.returncode}: {r.stdout!r} {r.stderr!r}")
        self.assertNotIn("Traceback", r.stderr)
        lines = [x for x in r.stderr.split("\n") if x.strip()]
        self.assertEqual(len(lines), 1, r.stderr)
        self.assertTrue(lines[0].startswith("error: "), lines[0])

    def test_no_input_at_all(self):
        self.assertBad(cli())

    def test_bundle_and_feed_together(self):
        self.assertBad(cli(os.devnull, "--feed", folder(), *GOOD))

    def test_missing_feed_folder(self):
        self.assertBad(cli("--feed", "/no/such/folder", *GOOD))

    def test_missing_bundle_file(self):
        self.assertBad(cli("/no/such/file.in"))

    def test_bundle_path_is_a_folder(self):
        self.assertBad(cli(tempfile.mkdtemp()))

    def test_missing_table_file(self):
        d = folder()
        os.remove(os.path.join(d, "stop_times.txt"))
        self.assertBad(cli("--feed", d, *GOOD))

    def test_missing_column(self):
        d = folder()
        edit(d, "stops.txt", lambda t: t.replace("stop_name", "name"))
        self.assertBad(cli("--feed", d, *GOOD))

    def test_malformed_time_in_timetable(self):
        d = folder()
        edit(d, "stop_times.txt", lambda t: t.replace("08:00:00", "8h00"))
        self.assertBad(cli("--feed", d, *GOOD))

    def test_wrong_field_count(self):
        d = folder()
        edit(d, "stop_times.txt", lambda t: t.replace("T1,1,A", "T1,1"))
        self.assertBad(cli("--feed", d, *GOOD))

    def test_non_numeric_sequence(self):
        d = folder()
        edit(d, "stop_times.txt", lambda t: t.replace("T1,1,A", "T1,first,A"))
        self.assertBad(cli("--feed", d, *GOOD))

    def test_unknown_start_stop(self):
        self.assertBad(cli("--feed", folder(), "--from", "Z", "--to", "B", "--depart", "08:00"))

    def test_empty_start_stop(self):
        self.assertBad(cli("--feed", folder(), "--from", " ", "--to", "B", "--depart", "08:00"))

    def test_missing_destination(self):
        self.assertBad(cli("--feed", folder(), "--from", "A", "--depart", "08:00"))

    def test_bad_departure_time(self):
        for bad in ("lunch", "25:61", "13:00pm", "8:30 xm"):
            with self.subTest(depart=bad):
                self.assertBad(cli("--feed", folder(), "--from", "A", "--to", "B", "--depart", bad))

    def test_bad_date(self):
        self.assertBad(cli("--feed", folder(), *GOOD, "--date", "03/04/2026"))
        self.assertBad(cli("--feed", folder(), *GOOD, "--date", "2026-02-30"))

    def test_empty_feed_has_no_stops(self):
        d = tempfile.mkdtemp()
        for name, header in (("stops.txt", "stop_id,stop_name"), ("routes.txt", "route_id"),
                             ("trips.txt", "route_id,trip_id,service_id"),
                             ("stop_times.txt", "trip_id,stop_sequence,stop_id,arrival_time,departure_time")):
            with open(os.path.join(d, name), "w") as f:
                f.write(header + "\n")
        self.assertBad(cli("--feed", d, *GOOD))

    def test_bundle_without_a_required_section(self):
        text = bundle_text(model(STOPS, TRIPS), "A", "B", 28800).replace("[trips]", "[trip]")
        d = tempfile.mkdtemp()
        p = os.path.join(d, "x.in")
        with open(p, "w") as f:
            f.write(text)
        self.assertBad(cli(p))

    def test_bundle_with_unknown_section(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "x.in")
        with open(p, "w") as f:
            f.write("[weather]\na,b\n")
        self.assertBad(cli(p))

    def test_non_utf8_file(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "x.in")
        with open(p, "wb") as f:
            f.write(b"\xff\xfe\x00bad")
        self.assertBad(cli(p))


if __name__ == "__main__":
    unittest.main()
