"""Adapter for routeopt (python -m routeopt). Products are passed on their shelf cell as is."""
import sys
from pathlib import Path

SHIM = '''import os, sys
sys.path.insert(0, os.getcwd())
from routeopt.cli import main
sys.exit(main(sys.argv[1:]))
'''


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt.planner import plan_routes
    from routeopt.simulate import BasketSimulator
    from routeopt.store import Store, parse_shopping_list

    data = {"name": "canon", "cell_size_m": 1.0, "layout": canon["grid"],
            "entrance": list(canon["station"]),
            "products": [{"id": i, "name": p["name"], "row": p["shelf"][0], "col": p["shelf"][1]}
                         for i, p in canon["products"].items()]}
    store = Store.from_dict(data)
    prods = parse_shopping_list("\n".join(f"{i}:x" for i in canon["ids"]), store)
    sim = BasketSimulator(store)
    base, opt = plan_routes(store, prods)
    out = {}
    for key, r in (("list", base), ("opt", opt)):
        res = sim.run(r)
        out[key] = {"dist": res.distance_m, "time": res.time_to_prepare_s,
                    "speed": sim.walk_speed, "pick": sim.pick_time,
                    "trace": [list(e.cell) for e in res.events if e.kind == "move"]}
    out["round_trip"] = out["opt"]["trace"][-1:] == [list(canon["station"])] if out["opt"]["trace"] else True
    return out


def probe(sc, d, rp):
    m = {"name": "probe", "cell_size_m": 1.0, "layout": rp.GRID,
         "entrance": [rp.START[1], rp.START[0]],
         "products": [{"id": p, "name": rp.NAMES[p], "row": r, "col": c} for p, (r, c) in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    (d / "shim.py").write_text(SHIM)
    return [str(Path(d).resolve() / "shim.py"), "run", "--store", str(d / "m.json"), "--list", str(d / "l.txt"), "--quiet"]
