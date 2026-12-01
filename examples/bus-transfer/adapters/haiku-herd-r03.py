"""Adapter for a Python project (package busplanner): library for worker, `-m busplanner` for probe."""
import sys


def _hm(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def _min(seconds):
    # whole minutes only; anything else stays non-integer so the scorer fails it
    return seconds // 60 if seconds % 60 == 0 else seconds / 60


def _network(canon):
    # a project route has one stop list, so split canon routes by stop sequence
    routes = {}
    for t in canon["trips"]:
        path = tuple(s for s, _, _ in t["times"])
        routes.setdefault((t["route"], path), []).append({
            "id": t["id"],
            "times": [_hm(a) if a == d else {"arrive": _hm(a), "depart": _hm(d)} for _, a, d in t["times"]],
        })
    seen, out = {}, []
    for (name, path), trips in routes.items():
        seen[name] = n = seen.get(name, 0) + 1
        out.append({"id": name if n == 1 else f"{name}~{n}", "stops": list(path), "trips": trips})
    return {"stops": [{"id": i, "name": n} for i, n in canon["stops"]], "routes": out}


def worker(project, canon):
    sys.path.insert(0, str(project))
    from busplanner import Timetable, plan

    timetable = Timetable(_network(canon))
    answers = []
    for q in canon["queries"]:
        j = plan(timetable, q["from"], q["to"], q["depart"] * 60, min_transfer=canon["min_change"] * 60)
        if not j.found:
            answers.append({"found": False})
            continue
        answers.append({"found": True, "arrival": _min(j.arrival), "legs": [
            {"trip": g.trip, "from": g.board, "dep": _min(g.board_time), "to": g.alight, "arr": _min(g.alight_time)}
            for g in j.legs]})
    return {"answers": answers}


def probe(sc, d, bp):
    path = d / ("absent.json" if sc == "missing_file" else "net.json")
    canon = bp.canon(sc)
    if sc == "malformed_timetable":
        path.write_text(bp.MALFORMED, encoding="utf-8")
    elif sc != "missing_file":
        path.write_text(bp.j(_network(canon)), encoding="utf-8")
    start, dest, depart = bp.query(sc)
    return ["-m", "busplanner", str(path), start, dest, depart, "--min-transfer", str(canon["min_change"])]
