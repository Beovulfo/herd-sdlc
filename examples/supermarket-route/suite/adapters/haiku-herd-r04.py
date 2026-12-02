import inspect
import sys
from pathlib import Path


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt import api
    grid = [list(r) for r in canon["grid"]]
    sr, sc = canon["station"]
    grid[sr][sc] = "S"
    prods = canon["products"]
    ids = canon["ids"]
    # shelf given as-is: the project resolves a '#' shelf to a walkable neighbour itself
    map_text = "\n".join("".join(r) for r in grid) + "\n---\n" + "\n".join(
        f"{i}:{p['name']}:{p['shelf'][0]},{p['shelf'][1]}" for i, p in prods.items()) + "\n"
    list_text = "\n".join(f"{i}:{prods[i]['name']}" for i in ids) + "\n"
    plan = api.prepare(map_text, list_text)
    params = inspect.signature(api.route_events).parameters
    step_s = params["step_s"].default
    pick_s = params["pick_s"].default
    out = {"round_trip": True}
    for key, which in (("list", api.LIST_ROUTE), ("opt", api.OPTIMIZED_ROUTE)):
        trace, last = [], None
        for ev in api.route_events(plan, which):
            last = ev
            if ev["event"] == "move":
                trace.append(list(ev["position"]))
        if list(last["position"]) != [sr, sc]:
            out["round_trip"] = False
        out[key] = {"dist": last["distance"], "time": last["time_s"],
                    "speed": 1 / step_s, "pick": pick_s, "trace": trace}
    return out


def probe(sc, d, rp):
    g = [list(r) for r in rp.GRID]
    g[rp.START[1]][rp.START[0]] = "S"
    m = "\n".join("".join(r) for r in g) + "\n---\n" + "\n".join(
        f"{p}:{rp.NAMES[p]}:{r},{c}" for p, (r, c) in rp.SHELF.items()) + "\n"
    mp = Path(d) / "m.txt"
    mp.write_text("{bad" if sc == "malformed_map" else m)
    lp = Path(d) / "l.txt"
    lp.write_text("".join(x + "\n" for x in rp.lines(sc)))
    return ["-m", "routeopt", str(mp), str(lp)]
