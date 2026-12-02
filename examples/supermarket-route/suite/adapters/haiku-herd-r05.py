import sys
from pathlib import Path

# The project needs distinct S and E cells, so S goes at the station and E on its first walkable
# neighbour (up, down, left, right). Its route then ends at E, not the station (round_trip False).


def _text(grid, station, products, ids, shelf):
    g = [list(r) for r in grid]
    for r, row in enumerate(g):
        for c, ch in enumerate(row):
            g[r][c] = "#" if ch == "#" else "."
    sr, sc = station
    g[sr][sc] = "S"
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        r, c = sr + dr, sc + dc
        if 0 <= r < len(g) and 0 <= c < len(g[0]) and g[r][c] == ".":
            g[r][c] = "E"
            break
    else:
        for r, row in enumerate(g):
            for c, ch in enumerate(row):
                if ch == "." and "E" not in "".join("".join(x) for x in g):
                    g[r][c] = "E"
    out = ["[map]"] + ["".join(r) for r in g] + ["[products]"]
    out += [f"{p}:{n}@{shelf[p][0]},{shelf[p][1]}" for p, n in products.items()]
    return "\n".join(out) + "\n", "\n".join(f"{i}:{products[i]}" for i in ids) + "\n"


def worker(project, canon):
    import inspect
    import tempfile
    sys.path.insert(0, str(project))
    from routeopt.model import parse_list, parse_store
    from routeopt.planner import Problem, best_order
    from routeopt.simulate import iter_steps, run
    names = {p: v["name"] for p, v in canon["products"].items()}
    shelf = {p: v["shelf"] for p, v in canon["products"].items()}
    mtext, ltext = _text(canon["grid"], canon["station"], names, canon["ids"], shelf)
    with tempfile.TemporaryDirectory() as t:
        mp = Path(t) / "m.txt"
        mp.write_text(mtext)
        store = parse_store(mtext, str(mp))
        ids = parse_list(ltext, store, "list")
    problem = Problem(store, ids)
    d = inspect.signature(iter_steps).parameters
    speed, pick = 1.0 / d["step_seconds"].default, d["pick_seconds"].default

    def route(order):
        _, s = run(problem, order)
        trace = [r["cell"] for r in iter_steps(problem, order) if r["action"] == "move"]
        return {"dist": s["distance_covered"], "time": s["time_to_prepare_basket"],
                "speed": speed, "pick": pick, "trace": trace}

    lst = route(list(range(1, problem.n + 1)))
    opt = route(best_order(problem))
    st = list(canon["station"])
    rt = bool(opt["trace"]) and opt["trace"][-1] == st
    return {"round_trip": rt, "list": lst, "opt": opt}


_SHIM = ("import os, runpy, sys\nsys.path.insert(0, os.getcwd())\n"
         "sys.argv[0] = 'routeopt.cli'\nrunpy.run_module('routeopt.cli', run_name='__main__')\n")


def probe(sc, d, rp):
    d = Path(d)
    names = {p: rp.NAMES[p] for p in rp.SHELF}
    mtext, _ = _text(rp.GRID, (rp.START[1], rp.START[0]), names, list(names), rp.SHELF)
    (d / "m.txt").write_text("{bad" if sc == "malformed_map" else mtext)
    (d / "l.txt").write_text("".join(x + "\n" for x in rp.lines(sc)))
    (d / "shim.py").write_text(_SHIM)
    return [str(d / "shim.py"), "solve", str(d / "m.txt"), "--list", str(d / "l.txt")]
