"""Adapter for route_optimizer (python -m route_optimizer run --map M.json --basket L.txt).

Project needs both an 'E' (entrance) and an 'X' (checkout) cell; one cell cannot hold both, so E goes
at the station and X at the station's first in-grid walkable neighbour (up, down, left, right).
Products take (x=col, y=row) of the shelf cell directly (the project accepts '#' cells).
"""
import inspect
import sys
from pathlib import Path


def _mark(grid, station):
    r, c = station
    g = [list(row) for row in grid]
    x = None
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        nr, nc = r + dr, c + dc
        if 0 <= nr < len(g) and 0 <= nc < len(g[0]) and g[nr][nc] != "#":
            x = (nr, nc)
            break
    if x is None:
        raise ValueError("station has no walkable neighbour for the checkout marker")
    g[r][c] = "E"
    g[x[0]][x[1]] = "X"
    return ["".join(row) for row in g]


def _map(grid, station, products):
    return {"name": "bench", "cell_size_m": 1.0, "grid": _mark(grid, station),
            "products": [{"id": i, "short_name": n, "x": s[1], "y": s[0]} for i, n, s in products]}


def worker(project, canon):
    sys.path.insert(0, str(project))
    from route_optimizer.planner import Planner
    from route_optimizer.simulator import compare, simulate
    from route_optimizer.store import Store, parse_basket

    prods = [(i, canon["products"][i]["name"], canon["products"][i]["shelf"]) for i in canon["ids"]]
    store = Store.from_dict(_map(canon["grid"], canon["station"], prods))
    items = parse_basket(store, [f"{i}:{n}" for i, n, _ in prods])
    planner = Planner(store, items)
    planner.optimal_order()
    res = compare(store, items, planner=planner)
    d = inspect.signature(simulate).parameters
    speed = d["walk_speed_mps"].default / store.cell_size_m
    pick = d["pick_time_s"].default

    def route(r):
        return {"dist": r.distance_m / store.cell_size_m, "time": r.time_to_prepare_s, "speed": speed,
                "pick": pick, "trace": [[store.xy(c)[1], store.xy(c)[0]] for c in r.trace[1:]]}

    lst, opt = route(res["baseline"]), route(res["optimized"])
    end = opt["trace"][-1] if opt["trace"] else list(canon["station"])
    end2 = lst["trace"][-1] if lst["trace"] else list(canon["station"])
    return {"round_trip": end == list(canon["station"]) and end2 == list(canon["station"]),
            "list": lst, "opt": opt}


def probe(sc, d, rp):
    d = Path(d)
    prods = [(p, rp.NAMES[p], rp.SHELF[p]) for p in rp.SHELF]
    m = _map(rp.GRID, (rp.START[1], rp.START[0]), prods)
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("".join(x + "\n" for x in rp.lines(sc)))
    return ["-m", "route_optimizer", "run", "--map", str(d / "m.json"), "--basket", str(d / "l.txt")]
