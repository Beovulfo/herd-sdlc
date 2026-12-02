"""Adapter for supermarket_route (python -m supermarket_route compare --map M.json --order L.json).

Project map: JSON {name, cell_size_m, layout, products[{id,name,x=col,y=row}]}; layout chars '.', '#',
'E' (entrance), 'C' (checkout). The project needs two distinct cells, E and C, and takes the shelf
cell itself (it picks the N,E,S,W walkable neighbour). Canon has one station: E goes on the station,
C on the first in-grid walkable neighbour (up, down, left, right), so the project's route ends there.
"""
import json
import sys
from pathlib import Path

SHIM = '''import os, runpy, sys
sys.path.insert(0, os.getcwd())
sys.argv[0] = "supermarket_route"
runpy.run_module("supermarket_route", run_name="__main__", alter_sys=True)
'''


def _layout(grid, station):
    """grid rows (row/col), station (row, col) -> layout with E at station and C beside it."""
    g = [[("#" if ch == "#" else ".") for ch in row] for row in grid]
    r, c = station
    chk = None
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        rr, cc = r + dr, c + dc
        if 0 <= rr < len(g) and 0 <= cc < len(g[0]) and g[rr][cc] != "#":
            chk = (rr, cc)
            break
    if chk is None:
        chk = next(((i, j) for i in range(len(g)) for j in range(len(g[0]))
                    if g[i][j] != "#" and (i, j) != (r, c)), (r, c))
    g[chk[0]][chk[1]] = "C"
    g[r][c] = "E"
    return ["".join(row) for row in g]


def worker(project, canon):
    sys.path.insert(0, str(project))
    from supermarket_route.pathing import PathFinder
    from supermarket_route.planner import build_plans
    from supermarket_route.simulator import Simulator
    from supermarket_route.store import Store, parse_order

    station = tuple(canon["station"])
    products = [{"id": pid, "name": p["name"], "x": p["shelf"][1], "y": p["shelf"][0]}
                for pid, p in canon["products"].items()]
    store = Store.from_dict({"name": "canon", "cell_size_m": 1.0,
                             "layout": _layout(canon["grid"], station), "products": products})
    prods = parse_order(store, canon["ids"])
    pf = PathFinder(store)
    sim = Simulator(store, pf)
    cmp = build_plans(store, pf, sim, prods)

    def run(plan):
        trace = []
        last = None
        for ev in sim.events(plan.stops):
            if ev.kind == "move":
                trace.append([ev.cell[1], ev.cell[0]])
            last = ev
        k = sim.run(plan.stops)
        return {"dist": k.distance_m, "time": k.time_to_prepare_s, "speed": sim.walk,
                "pick": sim.pick, "trace": trace}, last

    lst, last_l = run(cmp.baseline)
    opt, last_o = run(cmp.optimized)
    end = lambda last: list(last.cell[::-1]) == list(station)
    return {"round_trip": bool(end(last_l) and end(last_o)), "list": lst, "opt": opt}


def probe(sc, d, rp):
    d = Path(d)
    layout = _layout(rp.GRID, (rp.START[1], rp.START[0]))
    m = {"name": "probe", "cell_size_m": 1.0, "layout": layout,
         "products": [{"id": p, "name": rp.NAMES[p], "x": s[1], "y": s[0]} for p, s in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.json").write_text(rp.j(rp.lines(sc)))
    (d / "shim.py").write_text(SHIM)
    return [str(d / "shim.py"), "compare", "--map", str(d / "m.json"), "--order", str(d / "l.json")]
