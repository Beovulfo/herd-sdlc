"""Adapter for bus-haiku-herd-v0.18.1-r02 (planner.py). See ADAPTER_SPEC.md."""
import json
import sys
import tempfile
from pathlib import Path


def _hm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _min(text):
    h, m = text.split(":")  # seconds in the output would raise: not a whole minute
    return int(h) * 60 + int(m)


def _network(canon):
    # A project route has one fixed stop list, so a canon route with several stop
    # sequences becomes several project routes. Trip ids stay the canon ones.
    routes, count = {}, {}
    for t in canon["trips"]:
        seq = tuple(s for s, _, _ in t["times"])
        key = (t["route"], seq)
        if key not in routes:
            n = count[t["route"]] = count.get(t["route"], 0) + 1
            rid = t["route"] if n == 1 else f"{t['route']}#{n}"
            routes[key] = {"id": rid, "stops": list(seq), "trips": []}
        routes[key]["trips"].append({"id": t["id"], "times": [_hm(d) for _, _, d in t["times"]]})
    return {"stops": [{"id": i, "name": n} for i, n in canon["stops"]], "routes": list(routes.values())}


def worker(project: Path, canon: dict) -> dict:
    sys.path.insert(0, str(project))
    sys.dont_write_bytecode = True  # the project is read-only
    import planner

    with tempfile.TemporaryDirectory() as t:
        path = Path(t) / "net.json"
        path.write_text(json.dumps(_network(canon)), encoding="utf-8")
        net = planner.load_network(str(path))
    # The project's own --min-change parser: it refuses values below 3 minutes.
    min_change = planner.parse_min_change(str(canon["min_change"]))
    answers = []
    for q in canon["queries"]:
        start = planner.resolve_stop(net, q["from"], "start")
        dest = planner.resolve_stop(net, q["to"], "destination")
        res = planner.find_journey(net, start, dest, planner.parse_time(_hm(q["depart"]), "departure time"), min_change)
        if res is None:
            answers.append({"found": False})
            continue
        out = planner.journey_json(res)
        answers.append({"found": True, "arrival": _min(out["arrival"]), "legs": [
            {"trip": g["trip"], "from": g["from"], "dep": _min(g["board"]), "to": g["to"], "arr": _min(g["alight"])}
            for g in out["legs"]]})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    canon = bp.canon(sc)
    path = d / "net.json"
    if sc == "missing_file":
        path = d / "absent.json"
    elif sc == "malformed_timetable":
        path.write_text(bp.MALFORMED, encoding="utf-8")
    else:
        path.write_text(bp.j(_network(canon)), encoding="utf-8")
    start, dest, depart = bp.query(sc)
    return ["planner.py", str(path), start, dest, depart, "--min-change", str(canon["min_change"])]
