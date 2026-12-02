"""Adapter for bus-haiku-plain-r08 (Go, GTFS). Builds from a temp copy; the project is only read."""
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DATE = "2026-12-01"

# Loads the feed once and answers every query with the project's own planner.Load and Network.Plan.
DRIVER = r'''
package main

import (
	"encoding/json"
	"os"

	"journeyplanner/planner"
)

func main() {
	var in struct {
		Dir, Date string
		MinChange int32
		Queries   []struct{ From, To, Depart string }
	}
	must(json.NewDecoder(os.Stdin).Decode(&in))
	out := make([]*planner.Journey, len(in.Queries))
	day, err := planner.ParseDate(in.Date)
	must(err)
	net, _, err := planner.Load(in.Dir, planner.Options{MaxWalkM: -1})
	if err != nil {
		os.Stderr.WriteString(err.Error() + "\n")
	} else {
		for i, q := range in.Queries {
			dep, err := planner.ParseClock(q.Depart)
			must(err)
			j, err := net.Plan(planner.Query{From: q.From, To: q.To, Day: day, Depart: dep, MinChange: in.MinChange * 60})
			if err == nil {
				out[i] = j
			}
		}
	}
	must(json.NewEncoder(os.Stdout).Encode(out))
}

func must(err error) {
	if err != nil {
		panic(err)
	}
}
'''

# runs with cwd = the project copy: build from a temp copy of it, then run the binary
SHIM = '''import shutil, subprocess, sys
shutil.copytree(".", {src!r}, ignore=shutil.ignore_patterns(".git"))
subprocess.run(["go", "build", "-o", {binary!r}, "./cmd/journey"], cwd={src!r}, check=True)
p = subprocess.run([{binary!r}, *sys.argv[1:]], capture_output=True)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
crash = p.returncode < 0 or b"panic:" in p.stderr or b"fatal error:" in p.stderr
if crash:
    print("Traceback (panic)", file=sys.stderr)
sys.exit(1 if p.returncode < 0 else p.returncode)
'''


def build(project, tmp, package, driver):
    src = tmp / "src"
    shutil.copytree(project, src, ignore=shutil.ignore_patterns(".git"))
    (src / "zz_adapter").mkdir()
    (src / "zz_adapter" / "main.go").write_text(driver)
    binary = tmp / "bin"
    p = subprocess.run(["go", "build", "-o", str(binary), package], cwd=src, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("go build failed: " + p.stderr)
    return binary


def clock(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def minutes(sec):
    if type(sec) is not int or sec % 60:
        raise ValueError(f"not a whole minute: {sec!r}")
    return sec // 60


def write_feed(feed, canon):
    feed.mkdir(parents=True, exist_ok=True)

    def table(name, header, rows):
        with open(feed / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(header.split(","))
            w.writerows(rows)

    # canon has no coordinates; walking is disabled, so they are unused
    table("stops.txt", "stop_id,stop_name,stop_lat,stop_lon", [[i, n, 0, 0] for i, n in canon["stops"]])
    table("routes.txt", "route_id,route_short_name",
          [[r, r] for r in dict.fromkeys(t["route"] for t in canon["trips"])])
    table("calendar_dates.txt", "service_id,date,exception_type", [["day", DATE.replace("-", ""), 1]])
    table("trips.txt", "route_id,service_id,trip_id", [[t["route"], "day", t["id"]] for t in canon["trips"]])
    table("stop_times.txt", "trip_id,stop_id,stop_sequence,arrival_time,departure_time",
          [[t["id"], s, n, clock(a) + ":00", clock(d) + ":00"]
           for t in canon["trips"] for n, (s, a, d) in enumerate(t["times"], 1)])


def worker(project: Path, canon: dict) -> dict:
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        binary = build(Path(project).resolve(), tmp, "./zz_adapter", DRIVER)
        write_feed(tmp / "feed", canon)
        request = {"Dir": str(tmp / "feed"), "Date": DATE, "MinChange": canon["min_change"],
                   "Queries": [{"From": q["from"], "To": q["to"], "Depart": clock(q["depart"])}
                               for q in canon["queries"]]}
        p = subprocess.run([str(binary)], input=json.dumps(request), capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError(f"planner crashed ({p.returncode}): {p.stderr}")
    answers = []
    for j in json.loads(p.stdout):
        if j is None:
            answers.append({"found": False})
            continue
        legs = []
        for leg in j["legs"] or []:
            if leg["mode"] != "bus":
                raise ValueError(f"unexpected non-bus leg: {leg}")
            legs.append({"trip": leg["trip_id"], "from": leg["from_id"], "dep": minutes(leg["depart"]),
                         "to": leg["to_id"], "arr": minutes(leg["arrive"])})
        answers.append({"found": True, "arrival": minutes(j["arrive"]), "legs": legs})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    d = Path(d).resolve()
    shim = d / "shim.py"
    shim.write_text(SHIM.format(src=str(d / "src"), binary=str(d / "bin")))
    canon = bp.canon(sc)
    feed = d / ("absent" if sc == "missing_file" else "feed")
    if sc != "missing_file":
        write_feed(feed, canon)
    if sc == "malformed_timetable":
        (feed / "stop_times.txt").write_text(bp.MALFORMED)
    start, dest, depart = bp.query(sc)
    return [str(shim), "-gtfs", str(feed), "-from", start, "-to", dest, "-depart", depart, "-date", DATE,
            "-min-change", str(canon["min_change"]), "-max-walk", "-1"]
