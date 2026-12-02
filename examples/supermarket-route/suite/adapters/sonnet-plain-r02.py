"""Adapter for routeopt (python -m routeopt). Uses its Python API: Store, Grid, plan, Timeline."""
import json
import sys
from pathlib import Path


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt.model import Grid, Store
    from routeopt.optimizer import plan
    from routeopt.simulate import Config, Timeline

    # map: layout rows (x = col, y = row); products at shelf cell (x, y); start = end = station
    r, c = canon["station"]
    d = {"layout": list(canon["grid"]), "start": [c, r], "end": [c, r],
         "products": [{"id": pid, "name": p["name"], "x": p["shelf"][1], "y": p["shelf"][0]}
                      for pid, p in canon["products"].items()]}
    store = Store.from_dict(d)
    grid = Grid(store)
    cfg = Config()
    opt, base = plan(store, grid, list(canon["ids"]))

    def out(route):
        tl = Timeline(route, grid, store, cfg)
        trace = []
        for k, cell in zip(tl.kind, tl.cell):
            if k == "move":
                x, y = grid.xy(cell)
                trace.append([y, x])
        return {"dist": tl.distance, "time": tl.finish_time,
                "speed": cfg.walk_speed_mps / cfg.cell_size_m, "pick": cfg.pick_time_s,
                "trace": trace}, tl

    o, otl = out(opt)
    b, btl = out(base)
    end = list(canon["station"])
    rt = all(t["trace"][-1:] in ([end], []) for t in (o, b))
    return {"round_trip": rt, "list": b, "opt": o}


def probe(sc, d, rp):
    m = {"layout": rp.GRID, "start": [rp.START[0], rp.START[1]], "end": [rp.START[0], rp.START[1]],
         "products": [{"id": p, "name": rp.NAMES[p], "x": rc[1], "y": rc[0]} for p, rc in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + "\n")
    return ["-m", "routeopt", "simulate", str(d / "m.json"), str(d / "l.txt")]
