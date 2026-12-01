"""Adapter for bus-haiku-herd-v0.18.1-r07. See ADAPTER_SPEC.md.

The project names only the route in its output, so each canon trip is written as its own route, id = trip id.
"""
import json
import sys
from pathlib import Path


def hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def minutes_of(seconds):
    m, rest = divmod(seconds, 60)
    return seconds / 60 if rest else m  # a float is left to fail the case


def network(canon):
    return {
        "min_transfer_min": canon["min_change"],
        "stops": [{"id": i, "name": n} for i, n in canon["stops"]],
        "routes": [{"id": t["id"], "stops": [s for s, _, _ in t["times"]],
                    "trips": [[hhmm(dep) for _, _, dep in t["times"]]]} for t in canon["trips"]],
    }


def worker(project: Path, canon: dict) -> dict:
    sys.path.insert(0, str(project))
    import planner

    net = planner.build_network(network(canon))
    answers = []
    for q in canon["queries"]:
        depart = planner.parse_time(hhmm(q["depart"]), "query depart")
        src, dst = net.stop_index.get(q["from"]), net.stop_index.get(q["to"])
        result = None if src is None or dst is None else planner.plan(net, src, dst, depart)
        if result is None:
            answers.append({"found": False})
            continue
        arrival, legs = result
        answers.append({"found": True, "arrival": minutes_of(arrival), "legs": [
            {"trip": trip, "from": net.stop_ids[a], "dep": minutes_of(dep),
             "to": net.stop_ids[b], "arr": minutes_of(arr)} for trip, a, dep, b, arr in legs]})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    path = Path(d) / ("absent.json" if sc == "missing_file" else "net.json")
    if sc == "malformed_timetable":
        path.write_text(bp.MALFORMED, encoding="utf-8")
    elif sc != "missing_file":
        start, dest, depart = bp.query(sc)
        data = network(bp.canon(sc))
        data["query"] = {"from": start, "to": dest, "depart": depart}
        path.write_text(bp.j(data), encoding="utf-8")
    return ["planner.py", str(path)]
