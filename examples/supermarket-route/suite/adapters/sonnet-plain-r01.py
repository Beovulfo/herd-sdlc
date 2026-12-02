"""Adapter for the routeopt project (python -m routeopt run --map M --list L)."""
import sys
from pathlib import Path

SHIM = '''import os, runpy, sys
sys.path.insert(0, os.getcwd())
runpy.run_module("routeopt", run_name="__main__")
'''


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt.optimizer import build_route, plan_order
    from routeopt.simulate import SimConfig, compare
    from routeopt.store import Product, StoreMap

    grid = [list("#" if c == "#" else "." for c in r) for r in canon["grid"]]
    sr, sc = canon["station"]
    grid[sr][sc] = "E"  # no K: the project ends at the entrance
    prods = [Product(i, p["name"], p["shelf"][1], p["shelf"][0]) for i, p in canon["products"].items()]
    store = StoreMap(["".join(r) for r in grid], prods)
    ids = list(canon["ids"])
    cfg = SimConfig()
    opt = build_route(store, plan_order(store, ids))
    base = build_route(store, ids)
    btl, otl, _ = compare(store, base, opt, cfg)

    def route(tl):
        xy = [store.xy(c) for c in tl.route.path[1:]]
        return {"dist": tl.total_distance, "time": tl.total_time,
                "speed": cfg.walk_speed_mps / store.cell_size_m, "pick": cfg.pick_time_s,
                "trace": [[y, x] for x, y in xy]}

    return {"round_trip": tl_end(opt, store) and tl_end(base, store), "list": route(btl), "opt": route(otl)}


def tl_end(route, store):
    return route.path[-1] == store.start


def probe(sc, d, rp):
    d = Path(d)
    g = list(rp.GRID)
    g[rp.START[1]] = g[rp.START[1]][:rp.START[0]] + "E" + g[rp.START[1]][rp.START[0] + 1:]
    m = {"grid": g, "products": [{"id": p, "name": rp.NAMES[p], "x": c, "y": r} for p, (r, c) in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + "\n" if rp.lines(sc) else "")
    (d / "shim.py").write_text(SHIM)
    return [str(d / "shim.py"), "run", "--map", str(d / "m.json"), "--list", str(d / "l.txt")]
