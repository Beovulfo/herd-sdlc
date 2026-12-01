"""Benchmark adapter for the project's planner.py. Standard library only; never changes the project."""
import json
import re
import sys
from pathlib import Path

TAKE = re.compile(r"Take (\S+) from (\S+) at (\d+:\d{2}) to (\S+) at (\d+:\d{2})")
ARRIVE = re.compile(r"Arrive (\S+) at (\d+:\d{2})")


def _hhmm(minutes):
    return "%02d:%02d" % divmod(minutes, 60)


def _minutes(text):
    hours, mins = text.split(":")
    return int(hours) * 60 + int(mins)


def _network(canon):
    # The output names a bus only by its route field, so the trip id is written there.
    lines = ["stop %s %s" % (sid, name) for sid, name in canon["stops"]]
    for trip in canon["trips"]:
        tokens = ["%s@%s" % (s, _hhmm(a) if a == d else _hhmm(a) + "/" + _hhmm(d))
                  for s, a, d in trip["times"]]
        lines.append("trip %s %s" % (trip["id"], " ".join(tokens)))
    return "".join(line + "\n" for line in lines)


def _answer(lines):
    # fullmatch: any unexpected line (or a time with seconds) fails loudly.
    arrival = _minutes(ARRIVE.fullmatch(lines[0]).group(2))
    legs = []
    for line in lines[1:]:
        if line.startswith("Change at "):
            continue
        trip, src, dep, dst, arr = TAKE.fullmatch(line).groups()
        legs.append({"trip": trip, "from": src, "dep": _minutes(dep), "to": dst, "arr": _minutes(arr)})
    return {"found": True, "arrival": arrival, "legs": legs}


def worker(project: Path, canon: dict) -> dict:
    import tempfile

    sys.path.insert(0, str(project))
    sys.dont_write_bytecode = True  # the project folder is read-only
    import planner

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "net.txt"
        path.write_text(_network(canon), encoding="utf-8")
        net = planner.load_network(str(path))
    answers = []
    for q in canon["queries"]:
        origin = net.resolve(q["from"], "from")
        dest = net.resolve(q["to"], "to")
        journey = planner.plan(net, origin, dest, planner.parse_time(_hhmm(q["depart"])),
                               canon["min_change"] * 60)
        answers.append({"found": False} if journey is None
                       else _answer(planner.format_journey(net, journey, dest)))
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    canon = bp.canon(sc)
    start, dest, depart = bp.query(sc)
    path = d / "net.txt"
    if sc == "missing_file":
        path = d / "absent.txt"
    elif sc == "malformed_timetable":
        path.write_text(bp.MALFORMED, encoding="utf-8")
    else:
        path.write_text(_network(canon), encoding="utf-8")
    return ["planner.py", str(path), "--from", start, "--to", dest, "--depart", depart,
            "--min-change", str(canon["min_change"])]
