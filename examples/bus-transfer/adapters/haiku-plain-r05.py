"""Adapter for a Go GTFS planner (module "busplan"). Builds from a temp copy; never writes to the project."""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DAY = "20261201"  # a Tuesday; the worker's only service date, so nothing wraps to another day

DRIVER = r'''package main

import (
	"encoding/json"
	"errors"
	"os"
	"time"

	"busplan"
)

type query struct {
	From, To string
	Depart   int
}

func check(err error) {
	if err != nil {
		os.Stderr.WriteString("error: " + err.Error() + "\n")
		os.Exit(1)
	}
}

func main() {
	var in struct {
		MinChange int
		Queries   []query
	}
	check(json.NewDecoder(os.Stdin).Decode(&in))
	net, err := busplan.Load(os.Args[1], busplan.Options{})
	check(err)
	pl := net.NewPlanner()
	out := []any{}
	for _, q := range in.Queries {
		o, err := net.FindStops(q.From)
		check(err)
		d, err := net.FindStops(q.To)
		check(err)
		j, err := pl.Plan(busplan.Query{Origin: o, Destination: d,
			Date:   time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC),
			Depart: q.Depart, MinTransfer: in.MinChange})
		var nj *busplan.NoJourneyError
		if errors.As(err, &nj) {
			out = append(out, nil)
			continue
		}
		check(err)
		out = append(out, j)
	}
	check(json.NewEncoder(os.Stdout).Encode(out))
}
'''

SHIM = '''import importlib.util, os, subprocess, sys
from pathlib import Path
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("adapter", {adapter!r})
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)
exe = Path(__file__).with_name("busplan.bin")
adapter.build(Path(os.environ.get("BUS_PROJECT") or os.getcwd()).resolve(), exe)
p = subprocess.run([str(exe), *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stdout.flush()
sys.stderr.buffer.write(p.stderr)
if p.returncode < 0 or (b"goroutine " in p.stderr and (b"panic:" in p.stderr or b"fatal error:" in p.stderr)):
    sys.stderr.write("\\nTraceback (panic)\\n")
sys.exit(p.returncode if p.returncode >= 0 else 128 - p.returncode)
'''


def build(project, out, driver=False):
    """Build the project's CLI (or the library driver) from a temp copy into `out`."""
    with tempfile.TemporaryDirectory() as t:
        src = Path(t) / "src"
        shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git", ".herd"), symlinks=True)
        pkg = "./cmd/busplan"
        if driver:
            pkg = "./cmd/zzadapter"
            (src / pkg).mkdir()
            (src / pkg / "main.go").write_text(DRIVER)
        p = subprocess.run(["go", "build", "-o", str(out), pkg], cwd=src, capture_output=True, text=True,
                           env={**os.environ, "GOTOOLCHAIN": "local", "GOWORK": "off"})
        if p.returncode:
            raise RuntimeError("go build failed: " + p.stderr)


def clock(m):
    return f"{m // 60:02d}:{m % 60:02d}:00"


def write_feed(d, canon, start, end):
    d.mkdir(parents=True, exist_ok=True)

    def table(name, header, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)

    trips = canon["trips"]
    table("stops.txt", ["stop_id", "stop_name"], canon["stops"])
    table("routes.txt", ["route_id", "route_short_name"], [[r, r] for r in dict.fromkeys(t["route"] for t in trips)])
    table("trips.txt", ["route_id", "service_id", "trip_id"], [[t["route"], "S", t["id"]] for t in trips])
    table("stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
          [[t["id"], clock(a), clock(dep), s, i] for t in trips for i, (s, a, dep) in enumerate(t["times"], 1)])
    table("calendar.txt", ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
                           "sunday", "start_date", "end_date"], [["S", 1, 1, 1, 1, 1, 1, 1, start, end]])


def minutes(sec):
    # A non-whole minute stays a float so the scorer fails it.
    return sec // 60 if sec % 60 == 0 else sec / 60


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        build(project, t / "driver", driver=True)
        write_feed(t / "feed", canon, DAY, DAY)
        req = {"MinChange": canon["min_change"] * 60,
               "Queries": [{"From": q["from"], "To": q["to"], "Depart": q["depart"] * 60} for q in canon["queries"]]}
        p = subprocess.run([str(t / "driver"), str(t / "feed")], input=json.dumps(req), capture_output=True,
                           text=True, timeout=600)
        if p.returncode:
            raise RuntimeError(f"planner exit {p.returncode}: {p.stderr[-3000:]}")
        answers = []
        for j in json.loads(p.stdout):
            if j is None:
                answers.append({"found": False})
                continue
            legs = [{"trip": x["Trip"], "from": x["FromID"], "dep": minutes(x["Dep"]), "to": x["ToID"],
                     "arr": minutes(x["Arr"])} for x in (j["Legs"] or [])]
            answers.append({"found": True, "arrival": minutes(j["Arrive"]), "legs": legs})
        return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    shim = d / "shim.py"
    shim.write_text(SHIM.format(adapter=str(Path(__file__).resolve())))
    canon = bp.canon(sc)
    feed = d / ("absent" if sc == "missing_file" else "feed")
    if sc != "missing_file":
        # The CLI reads "08:30" as today, so the service runs every day.
        write_feed(feed, canon, "20000101", "20991231")
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED)
    start, dest, depart = bp.query(sc)
    return [str(shim), "-gtfs", str(feed), "-from", start, "-to", dest, "-depart", depart,
            "-min-transfer", str(canon["min_change"])]
