"""Adapter for routeopt (python3 -m routeopt FILE [--list FILE]).

Notes: the project needs exactly one S and one E (distinct cells), so S goes at the station and E on
its first walkable neighbour (up, down, left, right); the route therefore ends at E, not at the
station, and round_trip is reported False. Products on a blocked cell are passed as is (the project
picks from a neighbouring floor cell itself).
"""
import sys
from pathlib import Path


def _store_text(grid, station, products, shelf_of, names):
    g = [list(r) for r in grid]
    sr, sc = station
    h, w = len(g), len(g[0])
    end = None
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        r, c = sr + dr, sc + dc
        if 0 <= r < h and 0 <= c < w and g[r][c] != "#":
            end = (r, c)
            break
    if end is None:
        raise ValueError("no walkable neighbour of the station for E")
    for r in range(h):
        for c in range(w):
            g[r][c] = "#" if g[r][c] == "#" else "."
    g[sr][sc] = "S"
    g[end[0]][end[1]] = "E"
    out = ["MAP"] + ["".join(r) for r in g] + ["PRODUCTS"]
    for pid in products:
        r, c = shelf_of[pid]
        out.append(f"{pid}:{names[pid]}:{r}:{c}")
    return "\n".join(out) + "\n"


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt import solve
    from routeopt.sim import PICK_SECONDS, STEP_SECONDS

    prods = canon["products"]
    ids = list(canon["ids"])
    text = _store_text(canon["grid"], canon["station"], list(prods), {p: prods[p]["shelf"] for p in prods},
                       {p: prods[p]["name"] for p in prods})
    sol = solve(text, "\n".join(ids) + "\n")

    def route(run):
        return {"dist": run.distance, "time": run.time, "speed": 1 / STEP_SECONDS, "pick": PICK_SECONDS,
                "trace": [[s.row, s.col] for s in run.steps if s.kind == "move"]}

    return {"round_trip": False, "list": route(sol.baseline), "opt": route(sol.optimized)}


def probe(sc, d, rp):
    g = [list(r) for r in rp.GRID]
    sr, scol = rp.START[1], rp.START[0]
    end = None
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        r, c = sr + dr, scol + dc
        if 0 <= r < len(g) and 0 <= c < len(g[0]) and g[r][c] != "#":
            end = (r, c)
            break
    g[sr][scol] = "S"
    g[end[0]][end[1]] = "E"
    text = "MAP\n" + "\n".join("".join(r) for r in g) + "\nPRODUCTS\n"
    text += "".join(f"{p}:{rp.NAMES[p]}:{r}:{c}\n" for p, (r, c) in rp.SHELF.items())
    (d / "store.txt").write_text("{bad" if sc == "malformed_map" else text)
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    return ["-m", "routeopt", str(d / "store.txt"), "--list", str(d / "l.txt")]
