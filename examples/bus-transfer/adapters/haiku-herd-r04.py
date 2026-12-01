"""Adapter for bus-haiku-herd-v0.18.1-r04: Python package `busplanner`, line-based network file."""
import sys


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def minutes(seconds):
    # A part-minute stays non-integer so that the case fails, never rounded.
    return seconds // 60 if seconds % 60 == 0 else seconds / 60


def network_text(canon):
    lines = [f"stop {i} {name}" for i, name in canon["stops"]]
    route = None
    for t in canon["trips"]:
        if t["route"] != route:
            route = t["route"]
            lines.append(f"route {route}")
        lines.append(f"trip {t['id']} " + " ".join(f"{s} {hhmm(dep)}" for s, _arr, dep in t["times"]))
    return "".join(line + "\n" for line in lines)


def worker(project, canon):
    import tempfile
    from pathlib import Path

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(project))
    import busplanner

    with tempfile.TemporaryDirectory() as t:
        path = Path(t) / "net.txt"
        path.write_text(network_text(canon), encoding="utf-8")
        network = busplanner.load_network(str(path))
    answers = []
    for q in canon["queries"]:
        journey = busplanner.plan(network, q["from"], q["to"], hhmm(q["depart"]), min_transfer=canon["min_change"])
        if journey is None:
            answers.append({"found": False})
            continue
        answers.append({"found": True, "arrival": minutes(journey.arrive), "legs": [
            {"trip": leg.trip, "from": leg.board_stop, "dep": minutes(leg.board_time),
             "to": leg.alight_stop, "arr": minutes(leg.alight_time)} for leg in journey.legs]})
    return {"answers": answers}


def probe(sc, d, bp):
    path = d / ("absent.txt" if sc == "missing_file" else "net.txt")
    canon = bp.canon(sc)
    if sc != "missing_file":
        path.write_text(bp.MALFORMED if sc == "malformed_timetable" else network_text(canon), encoding="utf-8")
    start, dest, depart = bp.query(sc)
    return ["-m", "busplanner", str(path), start, dest, depart, "--min-transfer", str(canon["min_change"])]
