"""Adapter for supermarket_route (python -m supermarket_route route --map M.json --list L.txt).

Map: JSON {"grid", "cell_size_m", "products": [{id, short_name, x=col, y=row}]}, needs an 'E' and a 'K'.
The project cannot use one cell as both start and checkout, so E goes at the station and K on the
station's first walkable neighbour (up, down, left, right), else the first other walkable cell.
Products are given on their shelf cell; the project picks the access cell itself.
"""
import sys
from pathlib import Path


def _marked(grid, station):
    g = [list(r) for r in grid]
    r0, c0 = station
    k = None
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        r, c = r0 + dr, c0 + dc
        if 0 <= r < len(g) and 0 <= c < len(g[0]) and g[r][c] != "#":
            k = (r, c)
            break
    if k is None:
        k = next(((r, c) for r in range(len(g)) for c in range(len(g[0]))
                  if g[r][c] != "#" and (r, c) != (r0, c0)), (r0, c0))
    g[k[0]][k[1]] = "K"
    g[r0][c0] = "E"
    return ["".join(r) for r in g]


def worker(project: Path, canon: dict) -> dict:
    sys.path.insert(0, str(project))
    from supermarket_route.cli import build_parser
    from supermarket_route.pathing import WalkDistances
    from supermarket_route.planner import plan_list_order, plan_optimized
    from supermarket_route.simulator import run_route
    from supermarket_route.basket import resolve_basket
    from supermarket_route.store import Store

    st = Store.from_dict({
        "name": "canon", "cell_size_m": 1.0,
        "grid": _marked(canon["grid"], canon["station"]),
        "products": [{"id": i, "short_name": p["name"], "x": p["shelf"][1], "y": p["shelf"][0]}
                     for i, p in canon["products"].items()],
    })
    a = build_parser().parse_args(["route", "--map", "m", "--list", "l"])
    items, _ = resolve_basket(st, [(i, "") for i in canon["ids"]])
    dist = WalkDistances(st, cache_size=a.cache)
    plans = {"list": plan_list_order(st, dist, items),
             "opt": plan_optimized(st, dist, items, iterations=a.iterations, seed=a.seed)}
    out = {}
    for k, plan in plans.items():
        r = run_route(st, dist, plan, walk_speed_mps=a.walk_speed, pick_time_s=a.pick_time)
        out[k] = {"dist": r.distance_m, "time": r.time_to_prepare_s, "speed": a.walk_speed,
                  "pick": a.pick_time, "trace": [list(reversed(st.xy(c))) for c in r.trail[1:]]}
    end = out["list"]["trace"][-1] if out["list"]["trace"] else list(canon["station"])
    end2 = out["opt"]["trace"][-1] if out["opt"]["trace"] else list(canon["station"])
    out["round_trip"] = end == list(canon["station"]) and end2 == list(canon["station"])
    return out


def probe(sc: str, d: Path, rp) -> list:
    import json
    m = {"name": "probe", "cell_size_m": 1.0, "grid": _marked(rp.GRID, (rp.START[1], rp.START[0])),
         "products": [{"id": p, "short_name": rp.NAMES[p], "x": c, "y": r} for p, (r, c) in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    return ["-m", "supermarket_route", "route", "--map", str(d / "m.json"), "--list", str(d / "l.txt")]
