"""Adapter for bus-haiku-herd-v0.18.1-r10 (planner.py, line-based text feed)."""
import sys
from pathlib import Path


def _t(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def _feed(canon, queries):
    """The canon network as the project's feed: one route per trip, then the query lines."""
    lines = [f"stop {sid} {name}" for sid, name in canon["stops"]]
    for i, trip in enumerate(canon["trips"]):
        lines.append("route R%d %s" % (i, " ".join(s for s, _, _ in trip["times"])))
        lines.append("trip %s R%d %s" % (trip["id"], i, " ".join(_t(dep) for _, _, dep in trip["times"])))
    lines += [f"query {a} {b} {t}" for a, b, t in queries]
    return "\n".join(lines) + "\n"


def worker(project: Path, canon: dict) -> dict:
    sys.path.insert(0, str(project))
    import planner

    qs = canon["queries"]
    if not qs:
        return {"answers": []}
    # The feed needs exactly one query line; the network is loaded once and plan() is asked each query.
    first = (qs[0]["from"], qs[0]["to"], _t(qs[0]["depart"]))
    try:
        net, _ = planner.load(_feed(canon, [first]))
    except planner.PlanError:
        return {"answers": [{"found": False} for _ in qs]}

    answers = []
    for q in qs:
        try:
            # through the project's own time parser, as its feed would read it
            depart = planner.parse_time(_t(q["depart"]), "query")
            res = planner.plan(net, q["from"], q["to"], depart, canon["min_change"])
        except planner.PlanError:
            res = None
        if res is None:
            answers.append({"found": False})
            continue
        arrival, legs = res
        answers.append({"found": True, "arrival": arrival,
                        "legs": [{"trip": t, "from": a, "dep": d, "to": b, "arr": r} for t, a, d, b, r in legs]})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    feed = d / ("absent.txt" if sc == "missing_file" else "net.txt")
    canon = bp.canon(sc)
    if sc == "malformed_timetable":
        feed.write_text(bp.MALFORMED, encoding="utf-8")
    elif sc != "missing_file":
        feed.write_text(_feed(canon, [bp.query(sc)]), encoding="utf-8")
    return ["planner.py", str(feed), "--min-change", str(bp.canon("normal")["min_change"])]
