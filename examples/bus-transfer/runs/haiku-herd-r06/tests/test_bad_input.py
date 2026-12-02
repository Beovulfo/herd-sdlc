"""Bad input at every entry point: one 'error:' line on stderr, exit 2, no traceback, no stdout."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests.support import ROOT

OK_STOPS = [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Beta"}]
GOOD_ROUTE = {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}


def feed(**changes):
    data = {"stops": OK_STOPS, "routes": [GOOD_ROUTE]}
    data.update(changes)
    return data


CASES = {
    "top level is a list": ("raw", "[]"),
    "stops not a list": ("json", feed(stops=5)),
    "no stops": ("json", feed(stops=[])),
    "stop without name": ("json", feed(stops=[{"id": "A"}, {"id": "B", "name": "B"}])),
    "route with one stop": ("json", feed(routes=[{"id": "R1", "stops": ["A"], "trips": []}])),
    "unknown stop in route": ("json", feed(routes=[{"id": "R1", "stops": ["A", "Z"],
                                                   "trips": [["08:00", "08:10"]]}])),
    "trip with wrong length": ("json", feed(routes=[{"id": "R1", "stops": ["A", "B"],
                                                    "trips": [["08:00"]]}])),
    "times go backwards in a trip": ("json", feed(routes=[{"id": "R1", "stops": ["A", "B"],
                                                          "trips": [["08:10", "08:00"]]}])),
    "bad time text": ("json", feed(routes=[{"id": "R1", "stops": ["A", "B"],
                                            "trips": [["8:7x", "08:10"]]}])),
    "time as a number": ("json", feed(routes=[{"id": "R1", "stops": ["A", "B"],
                                              "trips": [[800, "08:10"]]}])),
    "duplicate route id": ("json", feed(routes=[GOOD_ROUTE, GOOD_ROUTE])),
    "truncated JSON": ("raw", "{"),
}

QUERY_CASES = {
    "unknown start stop": ["--from", "Q", "--to", "B", "--depart", "08:00"],
    "unknown destination": ["--from", "A", "--to", "Q", "--depart", "08:00"],
    "bad departure time": ["--from", "A", "--to", "B", "--depart", "8am"],
    "negative change time": ["--from", "A", "--to", "B", "--depart", "08:00", "--min-change", "-1"],
    "change time not a number": ["--from", "A", "--to", "B", "--depart", "08:00",
                                 "--min-change", "abc"],
    "change time nan": ["--from", "A", "--to", "B", "--depart", "08:00", "--min-change", "nan"],
}


class EntryPoints(unittest.TestCase):
    def run_busplan(self, feed_text, args):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "feed.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(feed_text)
            return subprocess.run([sys.executable, "-m", "busplan", path, *args], cwd=ROOT,
                                  capture_output=True, text=True)

    def assertRefused(self, done):
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertTrue(done.stderr.startswith("error:"), done.stderr)
        self.assertEqual(len(done.stderr.strip().splitlines()), 1, done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_bad_feeds_are_refused(self):
        base = ["--from", "A", "--to", "B", "--depart", "08:00"]
        for name, (kind, value) in CASES.items():
            text = value if kind == "raw" else json.dumps(value)
            with self.subTest(case=name):
                self.assertRefused(self.run_busplan(text, base))

    def test_bad_queries_are_refused(self):
        good = json.dumps(feed())
        for name, args in QUERY_CASES.items():
            with self.subTest(case=name):
                self.assertRefused(self.run_busplan(good, args))

    def test_missing_file_is_refused(self):
        done = subprocess.run([sys.executable, "-m", "busplan", "/no/such/feed.json", "--from",
                               "A", "--to", "B", "--depart", "08:00"], cwd=ROOT,
                              capture_output=True, text=True)
        self.assertRefused(done)

    def test_ambiguous_name_is_refused(self):
        text = json.dumps(feed(stops=[{"id": "A", "name": "Hub"}, {"id": "B", "name": "Hub"}],
                               routes=[]))
        self.assertRefused(self.run_busplan(text, ["--from", "Hub", "--to", "A",
                                                   "--depart", "08:00"]))


if __name__ == "__main__":
    unittest.main()
