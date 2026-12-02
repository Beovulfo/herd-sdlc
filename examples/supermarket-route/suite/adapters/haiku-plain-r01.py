"""Adapter for basket_router (python -m basket_router route --map M --list L)."""
import inspect
import json
import sys
from pathlib import Path

SHIM = '''import os, runpy, sys
sys.path.insert(0, os.getcwd())
sys.argv = ["basket_router"] + sys.argv[1:]
runpy.run_module("basket_router", run_name="__main__", alter_sys=True)
'''


def worker(project, canon):
    sys.path.insert(0, str(project))
    from basket_router.planner import plan_list_order, plan_optimised
    from basket_router.simulator import simulate
    from basket_router.store import StoreMap, load_shopping_list, resolve_items
    import tempfile

    st = canon["station"]
    data = {
        "name": "canon", "cell_size_m": 1.0, "layout": canon["grid"],
        "entrance": [st[1], st[0]], "checkout": [st[1], st[0]],
        "products": [{"id": i, "short_name": p["name"], "x": p["shelf"][1], "y": p["shelf"][0]}
                     for i, p in canon["products"].items()],
    }
    store = StoreMap.from_dict(data)
    with tempfile.TemporaryDirectory() as t:
        lp = Path(t) / "l.txt"
        lp.write_text("\n".join(f"{i}:{canon['products'][i]['name']}" for i in canon["ids"]) + "\n")
        products, _ = resolve_items(store, load_shopping_list(lp))
    sig = inspect.signature(simulate).parameters
    speed, pick = sig["walk_speed_mps"].default, sig["pick_time_s"].default

    def run(route):
        trace = []

        def on(ev):
            if ev.kind == "step":
                trace.append([ev.cell[1], ev.cell[0]])
        k = simulate(store, route, on_event=on)
        return {"dist": k.distance_covered_m, "time": k.time_to_prepare_basket_s,
                "speed": speed, "pick": pick, "trace": trace}

    lo = run(plan_list_order(store, products))
    op = run(plan_optimised(store, products))
    rt = all((not r["trace"] and True) or r["trace"][-1] == list(st) for r in (lo, op))
    return {"round_trip": bool(rt), "list": lo, "opt": op}


def probe(sc, d, rp):
    d = Path(d)
    m = {"name": "probe", "cell_size_m": 1.0, "layout": rp.GRID,
         "entrance": [rp.START[0], rp.START[1]], "checkout": [rp.START[0], rp.START[1]],
         "products": [{"id": p, "short_name": rp.NAMES[p], "x": c, "y": r}
                      for p, (r, c) in rp.SHELF.items()]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    (d / "shim.py").write_text(SHIM)
    return [str(d / "shim.py"), "route", "--map", str(d / "m.json"), "--list", str(d / "l.txt")]
