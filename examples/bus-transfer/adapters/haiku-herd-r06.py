"""Benchmark adapter for the busplan project (see ADAPTER_SPEC.md)."""
import sys


def _hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _minutes(seconds):
    # a time that is not a whole minute stays a float, so its case fails
    return seconds // 60 if seconds % 60 == 0 else seconds / 60


def _feed(canon):
    """The feed dict, and (route id, trip index) -> canon trip id."""
    routes, ids = {}, {}
    for t in canon["trips"]:
        key = (t["route"], tuple(s for s, _, _ in t["times"]))
        r = routes.get(key)
        if r is None:
            # one project route has one stop list: split a canon route that has several
            n = sum(k[0] == key[0] for k in routes)
            r = routes[key] = {"id": key[0] if not n else f"{key[0]}~{n}", "stops": list(key[1]), "trips": []}
        ids[r["id"], len(r["trips"])] = t["id"]
        r["trips"].append([_hhmm(a) if a == d else [_hhmm(a), _hhmm(d)] for _, a, d in t["times"]])
    return {"stops": [{"id": i, "name": n} for i, n in canon["stops"]], "routes": list(routes.values())}, ids


def worker(project, canon):
    sys.path.insert(0, str(project))
    import busplan

    data, ids = _feed(canon)
    feed = busplan.feed_from_data(data)
    answers = []
    for q in canon["queries"]:
        j = busplan.plan(feed, feed.resolve(q["from"]), feed.resolve(q["to"]),
                         busplan.parse_time(_hhmm(q["depart"])), canon["min_change"] * 60)
        if j is None:
            answers.append({"found": False})
            continue
        answers.append({"found": True, "arrival": _minutes(j.arrival), "legs": [
            {"trip": ids[leg.route, leg.trip], "from": leg.board, "dep": _minutes(leg.depart),
             "to": leg.alight, "arr": _minutes(leg.arrive)} for leg in j.legs]})
    return {"answers": answers}


def probe(sc, d, bp):
    path = d / "net.json"
    if sc == "missing_file":
        path = d / "absent.json"
    elif sc == "malformed_timetable":
        path.write_text(bp.MALFORMED)
    else:
        path.write_text(bp.j(_feed(bp.canon(sc))[0]))
    start, dest, depart = bp.query(sc)
    return ["-m", "busplan", str(path), "--from", start, "--to", dest, "--depart", depart,
            "--min-change", str(bp.canon(sc)["min_change"])]
