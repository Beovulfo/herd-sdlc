"""Adapter for a Go GTFS planner (busplan). Builds in a temp copy; the project is never changed."""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "2026-12-01"

# Library driver: the CLI prints route names, not trip ids, so call the public API.
DRIVER = r'''package main

import (
	"encoding/json"
	"os"

	"busplanner/planner"
)

type query struct {
	From, To, Depart string
}

type input struct {
	Dir, Date string
	MinChange int32
	Queries   []query
}

func main() {
	var in input
	if err := json.NewDecoder(os.Stdin).Decode(&in); err != nil {
		panic(err)
	}
	out := make([]*planner.Result, len(in.Queries))
	net, _, err := planner.LoadGTFS(in.Dir, planner.BuildOptions{MaxWalkMeters: 0, WalkSpeed: 1.2})
	if err == nil {
		day, err := planner.ParseDate(in.Date)
		if err != nil {
			panic(err)
		}
		s := planner.NewSearcher(net)
		for i, q := range in.Queries {
			from, e1 := net.ResolveStop(q.From)
			to, e2 := net.ResolveStop(q.To)
			dep, e3 := planner.ParseClock(q.Depart)
			if e1 != nil || e2 != nil || e3 != nil {
				continue
			}
			res, err := s.Earliest(planner.Query{From: from, To: to, Date: day, Depart: dep, MinChange: in.MinChange, DaysAhead: 0})
			if err == nil {
				out[i] = &res
			}
		}
	} else {
		os.Stderr.WriteString(err.Error() + "\n")
	}
	if err := json.NewEncoder(os.Stdout).Encode(out); err != nil {
		panic(err)
	}
}
'''

SHIM = r'''import os, re, shutil, subprocess, sys, tempfile
with tempfile.TemporaryDirectory() as t:
    src, exe = os.path.join(t, "src"), os.path.join(t, "busplan")
    shutil.copytree(os.getcwd(), src, ignore=shutil.ignore_patterns(".git"))
    b = subprocess.run(["go", "build", "-o", exe, "./cmd/busplan"], cwd=src, capture_output=True,
                       env={**os.environ, "GOTOOLCHAIN": "local"})
    if b.returncode:
        sys.stderr.buffer.write(b.stderr)
        sys.exit("Traceback (panic): build failed")
    p = subprocess.run([exe, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if p.returncode < 0 or re.search(rb"^(panic:|fatal error:)", p.stderr, re.M):
    print("Traceback (panic)", file=sys.stderr)
sys.exit(p.returncode if p.returncode >= 0 else 128 - p.returncode)
'''


def clock(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def minutes(seconds):
    if seconds % 60:
        raise ValueError(f"non-integer minute: {seconds} s")
    return seconds // 60


def write_feed(d, canon):
    d.mkdir(parents=True, exist_ok=True)

    def table(name, header, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header.split(","))
            w.writerows(rows)

    day = DATE.replace("-", "")
    table("stops.txt", "stop_id,stop_name,stop_lat,stop_lon", [[i, n, 0, 0] for i, n in canon["stops"]])
    table("routes.txt", "route_id,route_short_name",
          [[r, r] for r in dict.fromkeys(t["route"] for t in canon["trips"])])
    # one service day only, so the planner cannot use the previous or next day
    table("calendar.txt", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date",
          [["S", 1, 1, 1, 1, 1, 1, 1, day, day]])
    table("trips.txt", "route_id,service_id,trip_id", [[t["route"], "S", t["id"]] for t in canon["trips"]])
    table("stop_times.txt", "trip_id,arrival_time,departure_time,stop_id,stop_sequence",
          [[t["id"], clock(a) + ":00", clock(dp) + ":00", s, n]
           for t in canon["trips"] for n, (s, a, dp) in enumerate(t["times"], 1)])


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        src = t / "src"
        shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
        (src / "zz_adapter").mkdir()
        (src / "zz_adapter" / "main.go").write_text(DRIVER)
        exe = t / "driver"
        env = {**os.environ, "GOTOOLCHAIN": "local"}
        b = subprocess.run(["go", "build", "-o", str(exe), "./zz_adapter"], cwd=src, env=env,
                           capture_output=True, text=True)
        if b.returncode:
            raise RuntimeError("go build failed:\n" + b.stderr)
        write_feed(t / "feed", canon)
        req = {"Dir": str(t / "feed"), "Date": DATE, "MinChange": canon["min_change"] * 60,
               "Queries": [{"From": q["from"], "To": q["to"], "Depart": clock(q["depart"])} for q in canon["queries"]]}
        p = subprocess.run([str(exe)], input=json.dumps(req), capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError(f"planner crashed ({p.returncode}):\n{p.stderr}")
    answers = []
    for r in json.loads(p.stdout):
        if not r or not r["Found"]:
            answers.append({"found": False})
            continue
        legs = []
        for leg in r["Legs"] or []:
            if leg["Mode"] != "bus":
                raise ValueError(f"unexpected {leg['Mode']} leg with walking disabled")
            legs.append({"trip": leg["Trip"], "from": leg["FromID"], "dep": minutes(leg["Depart"]),
                         "to": leg["ToID"], "arr": minutes(leg["Arrive"])})
        answers.append({"found": True, "arrival": minutes(r["Arrive"]), "legs": legs})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    canon = bp.canon(sc)
    feed = d / ("absent" if sc == "missing_file" else "feed")
    if sc != "missing_file":
        write_feed(feed, canon)
    if sc == "malformed_timetable":
        (feed / "stop_times.txt").write_text(bp.MALFORMED)
    shim = d / "shim.py"
    shim.write_text(SHIM)
    start, dest, depart = bp.query(sc)
    return [str(shim), "-gtfs", str(feed), "-from", start, "-to", dest, "-depart", depart, "-date", DATE,
            "-min-change", f"{canon['min_change']}m", "-max-walk", "0"]
