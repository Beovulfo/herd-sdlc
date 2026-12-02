"""Adapter for routeopt (python3 -m routeopt simulate|summary --map M --list L).

Map is text: GRID rows (# . S E), then PRODUCTS lines id|name|x|y (x=col, y=row).
The format needs one S and one E on different cells, so S goes at the station and E on
the station's first walkable neighbour (up, down, left, right). Shelves on '#' cells are
passed as they are (the project picks from any neighbour).
"""
import re
import sys
from pathlib import Path


def _station_end(grid, r, c):
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        rr, cc = r + dr, c + dc
        if 0 <= rr < len(grid) and 0 <= cc < len(grid[0]) and grid[rr][cc] != "#":
            return rr, cc
    raise RuntimeError("station has no walkable neighbour for E")


def _map_text(grid, station, shelves, names):
    g = [list("#" if ch == "#" else "." for ch in row) for row in grid]
    r, c = station
    er, ec = _station_end(grid, r, c)
    g[r][c] = "S"
    g[er][ec] = "E"
    out = ["GRID"] + ["".join(row) for row in g] + ["PRODUCTS"]
    out += [f"{p}|{names[p]}|{sc}|{sr}" for p, (sr, sc) in shelves.items()]
    return "\n".join(out) + "\n"


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt.sim import simulate
    from routeopt.store import parse_map, parse_list, Dist
    from routeopt.plan import plan_baseline, PICK_SECONDS

    ids = canon["ids"]
    prods = canon["products"]
    map_text = _map_text(canon["grid"], canon["station"],
                         {p: tuple(prods[p]["shelf"]) for p in prods},
                         {p: prods[p]["name"] for p in prods})
    list_text = "\n".join(f"{p}:{prods[p]['name']}" for p in ids) + "\n"

    steps, summary = simulate(map_text, list_text)
    opt_trace = []
    for line in steps:
        m = re.search(r"at=\((\d+),(\d+)\) move$", line)
        if m:
            opt_trace.append([int(m.group(2)), int(m.group(1))])
    m = re.search(r"optimized: time=(\d+)s distance=(\d+)", summary[0])
    opt_time, opt_dist = int(m.group(1)), int(m.group(2))
    m = re.search(r"baseline: time=(\d+)s distance=(\d+)", summary[1])
    base_time, base_dist = int(m.group(1)), int(m.group(2))

    # The project simulates only the optimized route step by step; the list-order
    # route is walked here with the project's own plan_baseline and Dist.path.
    store = parse_map(map_text)
    D = Dist(store)
    base = plan_baseline(store, parse_list(list_text, store), D)
    cur, base_trace = store.start, []
    for cell in [c for _, c in base.stops] + [store.end]:
        for c in D.path(cur, cell)[1:]:
            x, y = store.xy(c)
            base_trace.append([y, x])
        cur = cell

    st = list(canon["station"])
    return {"round_trip": opt_trace[-1:] == [st] and base_trace[-1:] == [st],
            "list": {"dist": base_dist, "time": base_time, "speed": 1, "pick": PICK_SECONDS,
                     "trace": base_trace},
            "opt": {"dist": opt_dist, "time": opt_time, "speed": 1, "pick": PICK_SECONDS,
                    "trace": opt_trace}}


def probe(sc, d, rp):
    d = Path(d).resolve()
    grid = list(rp.GRID)
    r, c = rp.START[1], rp.START[0]
    text = _map_text(grid, (r, c), rp.SHELF, rp.NAMES)
    (d / "m.txt").write_text("{bad" if sc == "malformed_map" else text)
    (d / "l.txt").write_text("".join(x + "\n" for x in rp.lines(sc)))
    return ["-m", "routeopt", "summary", "--map", str(d / "m.txt"), "--list", str(d / "l.txt")]
