"""Adapter for bus-haiku-plain-r02 (Go, GTFS directory feed). worker() uses the library, probe() the CLI."""
import atexit
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

DAY = date(2026, 12, 1)
BASE = int(datetime(DAY.year, DAY.month, DAY.day, tzinfo=timezone.utc).timestamp())
_built = {}

# Calls only the library's public API, as the README shows. Added to the temp copy only.
DRIVER = r'''
package main

import (
	"encoding/json"
	"errors"
	"os"
	"time"

	bp "busplanner"
)

type Q struct {
	From, To string
	Depart   int64
}

func main() {
	var in struct {
		Feed      string
		MinChange int
		Queries   []Q
	}
	if err := json.NewDecoder(os.Stdin).Decode(&in); err != nil {
		panic(err)
	}
	tt, err := bp.Load(in.Feed)
	if err != nil {
		panic(err)
	}
	p := bp.NewPlanner(tt, time.Duration(in.MinChange)*time.Minute, bp.DefaultMaxJourney)
	out := []any{}
	for _, q := range in.Queries {
		var j *bp.Journey
		src, err := tt.FindStops(q.From)
		var dst []int32
		if err == nil {
			dst, err = tt.FindStops(q.To)
		}
		if err == nil {
			j, err = p.Plan(src, dst, q.Depart)
		}
		var nj *bp.NoJourneyError
		if errors.As(err, &nj) {
			out = append(out, map[string]any{"found": false})
			continue
		}
		if err != nil {
			out = append(out, map[string]any{"found": false, "error": err.Error()})
			continue
		}
		legs := []any{}
		for _, r := range j.Rides {
			a, z := r.Visits[0], r.Visits[len(r.Visits)-1]
			legs = append(legs, map[string]any{"trip": r.TripID, "from": tt.Stops[a.Stop].ID, "dep": a.Dep,
				"to": tt.Stops[z.Stop].ID, "arr": z.Arr})
		}
		out = append(out, map[string]any{"found": true, "arrival": j.Arrive, "legs": legs})
	}
	json.NewEncoder(os.Stdout).Encode(out)
}
'''


def _build(project, pkg):
    """Build ./cmd/<pkg> from a temp copy of the project; the project is never written."""
    key = (str(Path(project).resolve()), pkg)
    if key not in _built:
        t = Path(tempfile.mkdtemp(prefix="busadapter-"))
        atexit.register(shutil.rmtree, t, True)
        src = t / "src"
        shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
        if pkg == "zzdriver":
            (src / "cmd" / pkg).mkdir()
            (src / "cmd" / pkg / "main.go").write_text(DRIVER)
        subprocess.run(["go", "build", "-o", str(t / pkg), "./cmd/" + pkg], cwd=src, check=True, capture_output=True)
        _built[key] = str(t / pkg)
    return _built[key]


def _hms(m):
    return f"{m // 60:02d}:{m % 60:02d}:00"


def _csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _feed(d, canon, calendar_range=False):
    d.mkdir(parents=True, exist_ok=True)
    _csv(d / "stops.txt", ["stop_id", "stop_name"], canon["stops"])
    _csv(d / "trips.txt", ["route_id", "service_id", "trip_id"],
         [[t["route"], "S", t["id"]] for t in canon["trips"]])
    _csv(d / "stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
         [[t["id"], _hms(a), _hms(dep), s, i] for t in canon["trips"] for i, (s, a, dep) in enumerate(t["times"], 1)])
    if calendar_range:  # the CLI reads a bare "08:30" as today, so the service runs every day
        days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        _csv(d / "calendar.txt", ["service_id", *days, "start_date", "end_date"],
             [["S", *[1] * 7, "20200101", "20351231"]])
    else:  # one service day
        _csv(d / "calendar_dates.txt", ["service_id", "date", "exception_type"], [["S", f"{DAY:%Y%m%d}", 1]])


def _min(t):
    s = t - BASE
    return s // 60 if s % 60 == 0 else s / 60  # a part minute stays visible to the scorer


def worker(project, canon):
    exe = _build(project, "zzdriver")
    with tempfile.TemporaryDirectory() as t:
        _feed(Path(t), canon)
        req = {"feed": t, "minChange": canon["min_change"],
               "queries": [{"from": q["from"], "to": q["to"], "depart": BASE + q["depart"] * 60}
                           for q in canon["queries"]]}
        p = subprocess.run([exe], input=json.dumps(req), capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f"planner exit {p.returncode}: {p.stderr}")
    answers = json.loads(p.stdout)
    for a in answers:
        if a["found"]:
            a["arrival"] = _min(a["arrival"])
            for leg in a["legs"]:
                leg["dep"], leg["arr"] = _min(leg["dep"]), _min(leg["arr"])
    return {"answers": answers}


SHIM = '''import os, shutil, subprocess, sys, tempfile
t = tempfile.mkdtemp(prefix="busadapter-")
try:
    src, exe = os.path.join(t, "src"), os.path.join(t, "busplan")
    shutil.copytree(os.environ.get("BUS_PROJECT") or os.getcwd(), src, ignore=shutil.ignore_patterns(".git"))
    subprocess.run(["go", "build", "-o", exe, "./cmd/busplan"], cwd=src, check=True, capture_output=True)
    p = subprocess.run([exe, *sys.argv[1:]], capture_output=True)
finally:
    shutil.rmtree(t, True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if b"panic:" in p.stderr or b"fatal error:" in p.stderr:
    sys.stderr.write("\\nTraceback (panic)\\n")
sys.stdout.flush()
sys.stderr.flush()
if p.returncode < 0:
    os.kill(os.getpid(), -p.returncode)
sys.exit(p.returncode)
'''


def probe(sc, d, bp):
    d = Path(d).resolve()
    shim = d / "shim.py"
    shim.write_text(SHIM)
    feed = d / "feed"
    if sc == "missing_file":
        feed = d / "absent.json"
    else:
        _feed(feed, bp.canon(sc), calendar_range=True)
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED)
    start, dest, depart = bp.query(sc)
    minutes = bp.canon(sc)["min_change"]
    return [str(shim), "-feed", str(feed), "-from", start, "-to", dest, "-depart", depart, "-min-change", f"{minutes}m"]
