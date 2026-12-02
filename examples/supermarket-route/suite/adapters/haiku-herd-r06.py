"""Adapter for routeopt (python3 -m routeopt STORE [--list FILE]). Uses its own parser and planner."""
import sys


def _store_text(grid, station, products, list_lines=None):
    rows = [["#" if ch == "#" else "." for ch in r] for r in grid]
    rows[station[0]][station[1]] = "S"
    out = ["MAP"] + ["".join(r) for r in rows] + ["PRODUCTS"]
    out += [f"{p}:{n}@{r},{c}" for p, (n, (r, c)) in products.items()]
    if list_lines is not None:
        out += ["LIST"] + list_lines
    return "\n".join(out) + "\n"


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt.planner import plan
    from routeopt.store import parse_list, parse_store

    products = {p: (v["name"], tuple(v["shelf"])) for p, v in canon["products"].items()}
    lines = [f"{p}:{products[p][0]}" for p in canon["ids"]]
    text = _store_text(canon["grid"], canon["station"], products, lines)
    store, list_lines = parse_store(text)
    res = plan(store, parse_list(list_lines, store))
    w = res.width

    def route(r):
        trace = [list(divmod(cell, w)) for kind, cell, _ in r.steps if kind == "move"]
        # speed 1 cell/s per move, pick 1 s each (project's documented time model)
        return {"dist": r.distance, "time": r.time, "speed": 1.0, "pick": 1.0, "trace": trace}

    end = [list(divmod(res.list_route.steps[-1][1], w)), list(divmod(res.opt_route.steps[-1][1], w))]
    rt = all(e == list(canon["station"]) for e in end)
    return {"round_trip": rt, "list": route(res.list_route), "opt": route(res.opt_route)}


def probe(sc, d, rp):
    sr, sc_ = rp.START[1], rp.START[0]
    grid = [list(r) for r in rp.GRID]
    grid[sr][sc_] = "S"
    prods = {p: (rp.NAMES[p], rp.SHELF[p]) for p in rp.SHELF}
    text = "{bad" if sc == "malformed_map" else _store_text(["".join(r) for r in grid], (sr, sc_), prods)
    (d / "store.txt").write_text(text)
    (d / "l.txt").write_text("".join(x + "\n" for x in rp.lines(sc)))
    return ["-m", "routeopt", str(d / "store.txt"), "--list", str(d / "l.txt")]
