"""Adapter for suprouter (python -m suprouter). Map: JSON layout with S, products {x=col,y=row}; no C = round trip."""
import inspect
import sys
from pathlib import Path


def worker(project, canon):
    sys.path.insert(0, str(project))
    from suprouter.grid import Product, StoreMap
    from suprouter.optimizer import list_order_plan, optimize
    from suprouter.simulator import simulate

    sr, sc = canon["station"]
    rows = []
    for r, line in enumerate(canon["grid"]):
        rows.append("".join("#" if ch == "#" else ("S" if (r, c) == (sr, sc) else ".")
                            for c, ch in enumerate(line)))
    prods = [Product(pid, p["name"], p["shelf"][1], p["shelf"][0]) for pid, p in canon["products"].items()]
    store = StoreMap(rows, prods, "bench", 1.0)
    items = [(i, canon["products"][i]["name"]) for i in canon["ids"]]
    defaults = {k: v.default for k, v in inspect.signature(simulate).parameters.items()}
    speed, pick = defaults["walk_speed"], defaults["pick_time"]

    def route(plan):
        t = simulate(store, plan, speed, pick)
        trace = [[store.xy(i)[1], store.xy(i)[0]] for i in t.path[1:]]
        return {"dist": t.total_dist, "time": t.total_time, "speed": speed, "pick": pick, "trace": trace}

    opt = route(optimize(store, items, 3.0, 0))
    lst = route(list_order_plan(store, items))
    return {"round_trip": opt["trace"][-1:] == [[sr, sc]] and lst["trace"][-1:] == [[sr, sc]],
            "list": lst, "opt": opt}


def probe(sc, d, rp):
    g = [row for row in rp.GRID]
    r, c = rp.START[1], rp.START[0]
    g[r] = g[r][:c] + "S" + g[r][c + 1:]
    m = {"name": "probe", "cell_size_m": 1.0, "layout": g,
         "products": [{"id": p, "name": rp.NAMES[p], "x": s[1], "y": s[0]} for p, s in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("".join(x + "\n" for x in rp.lines(sc)))
    return ["-m", "suprouter", "route", "--map", str(d / "m.json"), "--list", str(d / "l.txt"), "--quiet"]
