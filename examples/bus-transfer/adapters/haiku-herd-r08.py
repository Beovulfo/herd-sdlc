"""Adapter for planner.py (JSON feed, times "HH:MM", hours may pass 23)."""
import json
import sys


def hhmm(m):
    return "%02d:%02d" % divmod(m, 60)


def feed(canon):
    # The project's legs name a route, not a trip: one project route per canon trip, with the trip's id.
    return {"stops": [{"id": i, "name": n} for i, n in canon["stops"]],
            "routes": [{"id": t["id"], "stops": [s for s, _, _ in t["times"]],
                        "trips": [[{"arrive": hhmm(a), "depart": hhmm(d)} for _, a, d in t["times"]]]}
                       for t in canon["trips"]]}


def worker(project, canon):
    sys.path.insert(0, str(project))
    import planner as p

    answers = []
    try:
        names, trips = p.build_network(json.loads(json.dumps(feed(canon))))
        mc = p.parse_min_change(str(canon["min_change"]))
    except p.PlannerError:
        return {"answers": [{"found": False} for _ in canon["queries"]]}
    for q in canon["queries"]:
        try:
            depart = p.parse_time(hhmm(q["depart"]))
            a, b = p.resolve(names, q["from"]), p.resolve(names, q["to"])
            r = p.render_json(a, b, depart, p.earliest_journey(trips, a, b, depart, mc))
        except p.PlannerError:
            r = {"found": False}
        if not r["found"]:
            answers.append({"found": False})
            continue
        answers.append({"found": True, "arrival": r["arrival_minutes"],
                        "legs": [{"trip": l["route"], "from": l["from"], "dep": l["depart_minutes"],
                                  "to": l["to"], "arr": l["arrive_minutes"]} for l in r["legs"]]})
    return {"answers": answers}


def probe(sc, d, bp):
    canon = bp.canon(sc)
    net = d / "net.json"
    if sc == "missing_file":
        net = d / "absent.json"
    elif sc == "malformed_timetable":
        net.write_text(bp.MALFORMED)
    else:
        net.write_text(bp.j(feed(canon)))
    start, dest, depart = bp.query(sc)
    return ["planner.py", str(net), "--from", start, "--to", dest, "--depart", depart,
            "--min-change", str(canon["min_change"])]
