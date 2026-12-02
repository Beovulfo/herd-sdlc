"""Adapter for routeopt (python -m routeopt). Map JSON: grid of '.'/'#', start/end [x, y], products x/y.
Shelf products are passed as-is: the project picks them from an adjacent cell itself."""
import json
import sys
from pathlib import Path

SHIM = '''import os, sys
sys.path.insert(0, os.getcwd())
from routeopt.cli import main
sys.exit(main(sys.argv[1:]))
'''


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt.store import parse_map
    from routeopt.simulate import compare
    grid = ["".join("#" if c == "#" else "." for c in r) for r in canon["grid"]]
    sr, sc = canon["station"]
    data = {"grid": grid, "start": [sc, sr], "end": [sc, sr],
            "products": [{"id": i, "name": p["name"], "x": p["shelf"][1], "y": p["shelf"][0]}
                         for i, p in canon["products"].items()]}
    store = parse_map(data)
    cmp = compare(store, list(canon["ids"]))

    def route(r):
        return {"dist": r.distance, "time": r.time, "speed": 1.0, "pick": 5.0,
                "trace": [[s.cell[1], s.cell[0]] for s in r.steps if s.action == "move"]}
    out = {"list": route(cmp.listorder), "opt": route(cmp.optimized)}
    out["round_trip"] = all(r["trace"] and r["trace"][-1] == [sr, sc] for r in (out["list"], out["opt"]))
    return out


def probe(sc, d, rp):
    m = {"grid": rp.GRID, "start": [rp.START[0], rp.START[1]],
         "end": [rp.START[0], rp.START[1]],
         "products": [{"id": p, "name": rp.NAMES[p], "x": c, "y": r} for p, (r, c) in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    (d / "shim.py").write_text(SHIM)
    return [str(d / "shim.py"), "simulate", "--map", str(d / "m.json"), "--list", str(d / "l.txt")]
