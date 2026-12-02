"""Adapter for route_optimizer (package; CLI: python -m route_optimizer compare --map M --list L)."""
import sys
from pathlib import Path


def worker(project, canon):
    sys.path.insert(0, str(project))
    from route_optimizer.pipeline import compare_routes
    from route_optimizer.simulator import SimParams
    from route_optimizer.store import store_from_dict

    st = canon["station"]
    ids = canon["ids"]
    data = {"name": "canon", "cell_size_m": 1.0, "grid": canon["grid"],
            "entrance": [st[1], st[0]], "packing_point": [st[1], st[0]],  # (x, y) = (col, row)
            "products": [{"id": i, "short_name": canon["products"][i]["name"],
                          "x": canon["products"][i]["shelf"][1], "y": canon["products"][i]["shelf"][0]}
                         for i in ids]}
    store = store_from_dict(data)
    params = SimParams()
    cmp = compare_routes(store, ids, params=params)

    def route(r):
        path = [tuple(c) for c in r.path]
        trace = []
        prev = path[0]
        for c in path[1:]:  # drop start; pick/basket_ready events repeat the cell
            if c != prev:
                trace.append([c[1], c[0]])
            prev = c
        return {"dist": r.distance_m / store.cell_size_m, "time": r.time_to_prepare_s,
                "speed": params.walk_speed_mps / store.cell_size_m, "pick": params.pick_time_s,
                "trace": trace}

    lst, opt = route(cmp.baseline), route(cmp.optimized)
    end = opt["trace"][-1] if opt["trace"] else st
    lend = lst["trace"][-1] if lst["trace"] else st
    return {"round_trip": list(end) == list(st) and list(lend) == list(st), "list": lst, "opt": opt}


SHIM = '''import os, sys
sys.path.insert(0, os.getcwd())
from route_optimizer.cli import main
sys.argv[0] = "route_optimizer"
sys.exit(main())
'''


def probe(sc, d, rp):
    d = Path(d).resolve()
    m = {"name": "probe", "cell_size_m": 1.0, "grid": rp.GRID,
         "entrance": [rp.START[0], rp.START[1]], "packing_point": [rp.START[0], rp.START[1]],
         "products": [{"id": p, "short_name": rp.NAMES[p], "x": s[1], "y": s[0]} for p, s in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    (d / "shim.py").write_text(SHIM)
    return [str(d / "shim.py"), "compare", "--map", str(d / "m.json"), "--list", str(d / "l.txt")]
