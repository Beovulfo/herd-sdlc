"""Adapter for routeopt (sm-sonnet-plain-r04). Project takes JSON map (x=col, y=row, S marker) and
shelf cells directly; no shelf-to-neighbour translation is needed."""
import json
import os
import sys
from pathlib import Path


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt.planner import RoutingContext, plan_route
    from routeopt.sim import Params, timeline
    from routeopt.store import Store, Product

    sr, sc = canon["station"]
    rows = []
    for r, line in enumerate(canon["grid"]):
        rows.append("".join("#" if ch == "#" else "." for ch in line))
    rows[sr] = rows[sr][:sc] + "S" + rows[sr][sc + 1:]
    prods = {pid: Product(pid, p["name"], p["shelf"][1], p["shelf"][0]) for pid, p in canon["products"].items()}
    store = Store("canon", rows, list(prods.values()), 1.0)
    chosen = [store.products[i] for i in canon["ids"]]
    ctx = RoutingContext(store, chosen)
    P = Params()
    out = {"round_trip": True}
    for key, strat in (("list", "list"), ("opt", "optimized")):
        plan = plan_route(ctx, strat) if strat == "list" else plan_route(ctx, strat, 1.0, 0)
        tl = timeline(store, plan, P)
        trace = [[e.y, e.x] for e in tl if e.kind == "move"]
        if not tl or (tl[-1].y, tl[-1].x) != (sr, sc):
            out["round_trip"] = False
        out[key] = {"dist": tl[-1].dist_m, "time": tl[-1].t, "speed": P.speed_mps / store.cell_m,
                    "pick": P.pick_s, "trace": trace}
    return out


SHIM = '''import os, subprocess, sys
p = subprocess.run([sys.executable, "-m", "routeopt", *sys.argv[1:]], cwd=os.getcwd(), capture_output=True, text=True)
sys.stdout.write(p.stdout)
sys.stderr.write(p.stderr)
if "Traceback" in p.stdout + p.stderr:
    print("Traceback (panic)", file=sys.stderr)
sys.exit(p.returncode)
'''


def probe(sc, d, rp):
    d = Path(d).resolve()
    g = list(rp.GRID)
    r, c = rp.START[1], rp.START[0]
    g[r] = g[r][:c] + "S" + g[r][c + 1:]
    m = {"name": "probe", "cell_m": 1.0, "grid": g,
         "products": [{"id": p, "name": rp.NAMES[p], "x": s[1], "y": s[0]} for p, s in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    (d / "shim.py").write_text(SHIM)
    return [str(d / "shim.py"), "run", "--store", str(d / "m.json"), "--list", str(d / "l.txt")]
