"""Adapter for a Go planner (module busplan, GTFS feed directory)."""
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "2026-12-01"  # the one service day of every feed written here (a Tuesday)

# Loads the feed once and calls the project's public Plan for each query.
DRIVER = r'''package main

import (
	"encoding/json"
	"os"
	"time"

	"busplan"
)

func main() {
	var in struct {
		Feed, Date string
		Transfer   int
		Queries    []struct{ From, To, Depart string }
	}
	if err := json.NewDecoder(os.Stdin).Decode(&in); err != nil {
		panic(err)
	}
	net, loadErr := busplan.Load(in.Feed)
	out := []*busplan.Journey{}
	for _, q := range in.Queries {
		var j *busplan.Journey
		if loadErr == nil {
			res, err := net.Plan(busplan.Query{From: q.From, To: q.To, Date: in.Date, Depart: q.Depart,
				Transfer: time.Duration(in.Transfer) * time.Minute})
			if err == nil {
				j = res
			} else {
				os.Stderr.WriteString(err.Error() + "\n")
			}
		} else {
			os.Stderr.WriteString(loadErr.Error() + "\n")
		}
		out = append(out, j)
	}
	if err := json.NewEncoder(os.Stdout).Encode(out); err != nil {
		panic(err)
	}
}
'''

SHIM = r'''import os, re, shutil, subprocess, sys, tempfile

project = os.environ.get("BUS_PROJECT") or os.getcwd()
with tempfile.TemporaryDirectory() as t:
    src, exe = os.path.join(t, "src"), os.path.join(t, "busplan.bin")
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
    b = subprocess.run(["go", "build", "-o", exe, "./cmd/busplan"], cwd=src, capture_output=True)
    if b.returncode:
        sys.stderr.buffer.write(b"Traceback (panic): build failed\n" + b.stderr)
        sys.exit(1)
    p = subprocess.run([exe, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
if p.returncode < 0 or re.search(rb"^(panic:|fatal error:)", p.stderr, re.M):
    sys.stderr.write("Traceback (panic)\n")
    sys.exit(p.returncode if p.returncode > 0 else 1)
sys.exit(p.returncode)
'''


def clock(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def minutes(text):
    """'HH:MM' or 'HH:MM (+Nd)' to minutes since midnight."""
    m = re.fullmatch(r"(\d+):(\d\d)(?: \(\+(\d+)d\))?", text)
    return int(m[1]) * 60 + int(m[2]) + int(m[3] or 0) * 1440


def write_feed(d, canon, names):
    d.mkdir(parents=True, exist_ok=True)

    def table(name, header, rows):
        with open(d / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header.split(","))
            w.writerows(rows)

    trips = canon["trips"]
    table("stops.txt", "stop_id,stop_name", [[i, names(i, n)] for i, n in canon["stops"]])
    table("routes.txt", "route_id,route_short_name", [[r, r] for r in sorted({t["route"] for t in trips})])
    table("calendar.txt", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date",
          [["S", 1, 1, 1, 1, 1, 1, 1, DATE.replace("-", ""), DATE.replace("-", "")]])
    table("trips.txt", "route_id,service_id,trip_id", [[t["route"], "S", t["id"]] for t in trips])
    table("stop_times.txt", "trip_id,arrival_time,departure_time,stop_id,stop_sequence",
          [[t["id"], clock(a), clock(dep), s, n] for t in trips for n, (s, a, dep) in enumerate(t["times"], 1)])


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        src, feed, exe = Path(t) / "src", Path(t) / "feed", Path(t) / "driver"
        shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
        (src / "cmd" / "zz_adapter").mkdir(parents=True)
        (src / "cmd" / "zz_adapter" / "main.go").write_text(DRIVER)
        subprocess.run(["go", "build", "-o", str(exe), "./cmd/zz_adapter"], cwd=src, check=True)
        # stop_name = stop id: legs report names only, so this maps them back to ids
        write_feed(feed, canon, lambda i, n: i)
        req = {"Feed": str(feed), "Date": DATE, "Transfer": canon["min_change"],
               "Queries": [{"From": q["from"], "To": q["to"], "Depart": clock(q["depart"])} for q in canon["queries"]]}
        p = subprocess.run([str(exe)], input=json.dumps(req), capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError(f"planner crashed ({p.returncode}): {p.stderr}")
    answers = []
    for j in json.loads(p.stdout):
        if j is None:
            answers.append({"found": False})
            continue
        legs = []
        for l in j["legs"]:
            if l["mode"] != "bus":
                raise RuntimeError(f"unexpected non-bus leg: {l}")
            legs.append({"trip": l["trip_id"], "from": l["from"], "dep": minutes(l["depart"]),
                         "to": l["to"], "arr": minutes(l["arrive"])})
        answers.append({"found": True, "arrival": minutes(j["arrive"]), "legs": legs})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list[str]:
    d = Path(d).resolve()
    shim = d / "shim.py"
    shim.write_text(SHIM)
    feed = d / ("absent" if sc == "missing_file" else "feed")
    if sc != "missing_file":
        write_feed(feed, bp.canon(sc), lambda i, n: n)
        if sc == "malformed_timetable":
            (feed / "stop_times.txt").write_text(bp.MALFORMED)
    start, dest, depart = bp.query(sc)
    min_change = bp.canon(sc)["min_change"]
    return [str(shim), "-gtfs", str(feed), "-from", start, "-to", dest, "-date", DATE,
            "-depart", depart, "-transfer", f"{min_change}m"]
