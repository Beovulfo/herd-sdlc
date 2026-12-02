"""Adapter for a Go GTFS planner (busplan). See ADAPTER_SPEC.md.

worker() builds a temp copy of the project plus a small helper that calls the project's own
gtfs.Load, journey.Build and Planner.Plan. probe() drives the project's CLI through a shim.
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "20261202"  # the one service day; the previous day has no service, so nothing wraps

HELPER = r'''package main

import (
	"encoding/json"
	"errors"
	"os"

	"busplan/internal/gtfs"
	"busplan/internal/journey"
)

type query struct {
	From, To string
	Depart   int32
}

func check(err error) {
	if err != nil {
		os.Stderr.WriteString(err.Error() + "\n")
		os.Exit(1)
	}
}

func main() {
	var in struct {
		Date        int
		MinTransfer int32
		Queries     []query
	}
	check(json.NewDecoder(os.Stdin).Decode(&in))
	feed, err := gtfs.Load(os.Args[1])
	check(err)
	tt := journey.Build(feed)
	p := journey.NewPlanner(tt)
	out := []any{}
	for _, q := range in.Queries {
		o, err := tt.FindStops(q.From)
		check(err)
		d, err := tt.FindStops(q.To)
		check(err)
		j, err := p.Plan(journey.Request{Origins: o, Destinations: d, FromName: q.From, ToName: q.To,
			Date: in.Date, Depart: q.Depart, MinTransfer: in.MinTransfer})
		var je *journey.Error
		if errors.As(err, &je) {
			out = append(out, nil)
			continue
		}
		check(err)
		out = append(out, j)
	}
	check(json.NewEncoder(os.Stdout).Encode(out))
}
'''

SHIM = r'''import os, shutil, subprocess, sys, tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as t:
    src = Path(t) / "src"
    shutil.copytree(os.environ.get("BUS_PROJECT") or os.getcwd(), src, ignore=shutil.ignore_patterns(".git"))
    exe = str(Path(t) / "busplan.bin")
    b = subprocess.run(["go", "build", "-o", exe, "./cmd/busplan"], cwd=src, capture_output=True)
    if b.returncode:
        sys.stderr.buffer.write(b"build failed\n" + b.stderr)
        sys.exit(3)
    p = subprocess.run([exe, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
err = p.stderr
if p.returncode < 0 or (p.returncode == 2 and (b"panic:" in err or b"fatal error:" in err)):
    sys.stderr.buffer.write(b"\nTraceback (panic)\n")
sys.exit(p.returncode if p.returncode >= 0 else 128 - p.returncode)
'''


def _hms(m):
    return f"{m // 60:02d}:{m % 60:02d}:00"


def _minutes(seconds):
    # a non-whole minute stays non-integer so that the case fails
    return seconds // 60 if seconds % 60 == 0 else seconds / 60


def _csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _feed(d, canon, names=True):
    """Write canon as a GTFS feed. The headsign carries the canon trip id."""
    d.mkdir(parents=True, exist_ok=True)
    _csv(d / "stops.txt", ["stop_id", "stop_name"], [[i, n if names else i] for i, n in canon["stops"]])
    routes = sorted({t["route"] for t in canon["trips"]})
    _csv(d / "routes.txt", ["route_id", "route_short_name"], [[r, r] for r in routes])
    _csv(d / "trips.txt", ["route_id", "service_id", "trip_id", "trip_headsign"],
         [[t["route"], "S", t["id"], t["id"]] for t in canon["trips"]])
    _csv(d / "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
         [[t["id"], _hms(a), _hms(dp), s, n] for t in canon["trips"] for n, (s, a, dp) in enumerate(t["times"], 1)])
    _csv(d / "calendar_dates.txt", ["service_id", "date", "exception_type"], [["S", DATE, "1"]])


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        src = t / "src"
        shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
        (src / "cmd" / "zz_adapter").mkdir(parents=True)
        (src / "cmd" / "zz_adapter" / "main.go").write_text(HELPER)
        exe = str(t / "helper.bin")
        b = subprocess.run(["go", "build", "-o", exe, "./cmd/zz_adapter"], cwd=src, capture_output=True, text=True)
        if b.returncode:
            raise RuntimeError("build failed: " + b.stderr)
        # stop_name = stop id, because the planner's legs report stop names
        _feed(t / "feed", canon, names=False)
        request = {"Date": int(DATE), "MinTransfer": canon["min_change"] * 60,
                   "Queries": [{"From": q["from"], "To": q["to"], "Depart": q["depart"] * 60}
                               for q in canon["queries"]]}
        p = subprocess.run([exe, str(t / "feed")], input=json.dumps(request), capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError(f"planner exit {p.returncode}: {p.stderr}")
    answers = []
    for j in json.loads(p.stdout):
        if j is None:
            answers.append({"found": False})
            continue
        answers.append({"found": True, "arrival": _minutes(j["Arrival"]), "legs": [
            {"trip": l["TripID"], "from": l["From"], "dep": _minutes(l["Dep"]), "to": l["To"],
             "arr": _minutes(l["Arr"])} for l in j["Legs"] or []]})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    canon = bp.canon(sc)
    start, dest, depart = bp.query(sc)
    feed = d / ("absent.json" if sc == "missing_file" else "feed")
    if sc != "missing_file":
        _feed(feed, canon)
    if sc == "malformed_timetable":
        (feed / "stop_times.txt").write_text(bp.MALFORMED)  # stop_times.txt is the timetable
    shim = d / "shim.py"
    shim.write_text(SHIM)
    return [str(shim), "-feed", str(feed), "-from", start, "-to", dest, "-date", f"{DATE[:4]}-{DATE[4:6]}-{DATE[6:]}",
            "-time", depart, "-min-change", f"{canon['min_change']}m"]
