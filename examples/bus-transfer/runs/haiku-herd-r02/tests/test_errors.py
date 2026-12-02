"""C6 and attack bad-input: every entry point refuses with one stderr line, exit 2, no traceback."""
import copy
import json
import os
import shutil
import tempfile
import unittest

from tests.test_support import PLANNER, run_cli

GOOD = {"stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"}],
        "routes": [{"id": "R1", "stops": ["A", "B"],
                    "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]}]}


def mutate(fn):
    raw = copy.deepcopy(GOOD)
    fn(raw)
    return raw


def route(raw):
    return raw["routes"][0]


CASES = {
    "empty object": {},
    "stops not a list": mutate(lambda r: r.__setitem__("stops", "A")),
    "routes not a list": mutate(lambda r: r.__setitem__("routes", {})),
    "stop not an object": mutate(lambda r: r["stops"].append("C")),
    "stop without id": mutate(lambda r: r["stops"].append({"name": "C"})),
    "stop with empty id": mutate(lambda r: r["stops"].append({"id": "", "name": "C"})),
    "stop with numeric id": mutate(lambda r: r["stops"].append({"id": 7, "name": "C"})),
    "stop without name": mutate(lambda r: r["stops"][0].pop("name")),
    "stop id given twice": mutate(lambda r: r["stops"].append({"id": "A", "name": "Again"})),
    "identical stop given twice": mutate(lambda r: r["stops"].append(dict(r["stops"][0]))),
    "route without id": mutate(lambda r: route(r).pop("id")),
    "route id given twice": mutate(lambda r: r["routes"].append(copy.deepcopy(route(r)))),
    "route with unknown stop": mutate(lambda r: route(r)["stops"].append("ZZ")),
    "route stops not a list": mutate(lambda r: route(r).__setitem__("stops", "AB")),
    "route without trips": mutate(lambda r: route(r).pop("trips")),
    "trip without id": mutate(lambda r: route(r)["trips"][0].pop("id")),
    "trip id given twice": mutate(lambda r: route(r)["trips"].append(copy.deepcopy(route(r)["trips"][0]))),
    "times one short": mutate(lambda r: route(r)["trips"][0].__setitem__("times", ["08:00"])),
    "times not a list": mutate(lambda r: route(r)["trips"][0].__setitem__("times", "08:00")),
    "time as a number": mutate(lambda r: route(r)["trips"][0].__setitem__("times", [8, "08:10"])),
    "time not a time": mutate(lambda r: route(r)["trips"][0].__setitem__("times", ["8am", "08:10"])),
    "negative time": mutate(lambda r: route(r)["trips"][0].__setitem__("times", ["-1:00", "08:10"])),
    "time goes backwards": mutate(lambda r: route(r)["trips"][0].__setitem__("times", ["08:10", "08:00"])),
    "trip is not an object": mutate(lambda r: route(r)["trips"].append(5)),
}


def write(folder, name, content):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        if isinstance(content, str):
            handle.write(content)
        else:
            json.dump(content, handle)
    return path


class BadInput(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="planner-errors-")
        self.good = write(self.folder, "good.json", GOOD)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def assertRefused(self, args, label):
        proc = run_cli(args)
        self.assertEqual(proc.returncode, 2, f"{label}: exit {proc.returncode}, stdout {proc.stdout!r}")
        self.assertEqual(proc.stdout, "", label)
        lines = proc.stderr.strip().splitlines()
        self.assertEqual(len(lines), 1, f"{label}: stderr {proc.stderr!r}")
        self.assertNotIn("Traceback", proc.stderr, label)

    def test_network_file_problems(self):
        self.assertRefused(["/nonexistent/none.json", "A", "B", "08:00"], "missing file")
        self.assertRefused([self.folder, "A", "B", "08:00"], "directory as file")
        self.assertRefused([write(self.folder, "empty.json", "")], "empty file")
        self.assertRefused([write(self.folder, "bad.json", "{not json")], "malformed json")
        self.assertRefused([write(self.folder, "arr.json", "[1, 2]"), "A", "B", "08:00"], "top level array")
        self.assertRefused([write(self.folder, "bin.json", b"\xff\xfe\x00".decode("latin-1")), "A", "B", "08:00"],
                           "binary garbage")
        for label, raw in CASES.items():
            path = write(self.folder, "case.json", raw)
            self.assertRefused([path, "A", "B", "08:00"], label)

    def test_stop_arguments(self):
        self.assertRefused([self.good, "ZZ", "B", "08:00"], "unknown start")
        self.assertRefused([self.good, "A", "ZZ", "08:00"], "unknown destination")
        self.assertRefused([self.good, "", "B", "08:00"], "empty start")

    def test_time_and_flags(self):
        for label, t in [("bad time", "8am"), ("minutes over 59", "08:61"), ("dot time", "8.00"),
                         ("empty time", ""), ("seconds over 59", "08:00:60"), ("negative time", "-8:00")]:
            self.assertRefused([self.good, "A", "B", t], label)
        for label, extra in [("min-change two", ["--min-change", "2"]), ("min-change word", ["--min-change", "abc"]),
                             ("min-change nan", ["--min-change", "nan"]), ("min-change inf", ["--min-change", "inf"]),
                             ("min-change missing", ["--min-change"]), ("unknown option", ["--fast"])]:
            self.assertRefused([self.good, "A", "B", "08:00", *extra], label)

    def test_missing_or_extra_arguments(self):
        self.assertRefused([self.good, "A", "B"], "missing time")
        self.assertRefused([], "no arguments")
        self.assertRefused([self.good, "A", "B", "08:00", "extra"], "extra argument")


if __name__ == "__main__":
    unittest.main()
