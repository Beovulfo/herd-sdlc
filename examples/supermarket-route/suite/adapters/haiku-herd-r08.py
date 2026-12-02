"""Adapter for supermarket/ (scenario text file, api.load/api.run, CLI via -m supermarket.cli).

Products on a shelf (#) are given at the shelf cell itself: the project picks from a walkable neighbour.
"""
import inspect
import sys


def _scenario(grid, station, shelves, names):
    g = [list(r) for r in grid]
    g[station[0]][station[1]] = "S"
    out = ["GRID"] + ["".join(r) for r in g] + ["PRODUCTS"]
    out += [f"{i}:{names[i]}@{r},{c}" for i, (r, c) in shelves.items()]
    return "\n".join(out) + "\n"


def worker(project, canon):
    sys.path.insert(0, str(project))
    from supermarket import api
    ps = canon["products"]
    text = _scenario(canon["grid"], canon["station"], {i: p["shelf"] for i, p in ps.items()},
                     {i: p["name"] for i, p in ps.items()})
    lst = "\n".join(f"{i}:{ps[i]['name']}" for i in canon["ids"]) + "\n"
    loaded = api.load(text, lst)
    d = inspect.signature(api.run).parameters
    speed, pick = d["walk_speed"].default, d["pick_seconds"].default
    res = {}
    for key, strat in (("list", "list-order"), ("opt", "optimized")):
        r = api.run(loaded, strat)
        trace = [[int(x) for x in e.where.split(",")] for e in r.events if e.kind == "move"]
        res[key] = {"dist": r.distance, "time": r.time, "speed": speed, "pick": pick, "trace": trace}
    res["round_trip"] = res["opt"]["trace"][-1:] == [list(canon["station"])] if res["opt"]["trace"] else True
    return res


SHIM = '''import os, sys
sys.path.insert(0, os.getcwd())
from supermarket.cli import main
sys.exit(main())
'''


def probe(sc, d, rp):
    g = [list(r) for r in rp.GRID]
    g[rp.START[1]][rp.START[0]] = "S"
    text = "{bad" if sc == "malformed_map" else "\n".join(
        ["GRID"] + ["".join(r) for r in g] + ["PRODUCTS"]
        + [f"{i}:{rp.NAMES[i]}@{r},{c}" for i, (r, c) in rp.SHELF.items()]) + "\n"
    (d / "m.txt").write_text(text)
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    (d / "shim.py").write_text(SHIM)
    return [str(d / "shim.py"), str(d / "m.txt"), "--list", str(d / "l.txt")]
