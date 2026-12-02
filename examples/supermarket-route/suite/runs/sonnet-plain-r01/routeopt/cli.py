import argparse
import csv
import json
import math
import random
import statistics
import sys
import time

from . import generate as gen
from .optimizer import build_route, plan_order
from .simulate import SimConfig, compare, fmt_t, steps_rows, write_html
from .store import MapError, StoreMap, Product, load_map, parse_shopping_list


def _cfg(a):
    return SimConfig(a.walk_speed, a.pick_time)


def _store_from_dict(d):
    return StoreMap(d["grid"], [Product(p["id"], p["name"], p["x"], p["y"]) for p in d["products"]],
                    d["name"], d["cell_size_m"])


def cmd_generate(a):
    d = gen.generate_store(a.layout, a.width, a.height, a.products, a.seed, a.lshape)
    with open(a.out, "w") as f:
        json.dump(d, f)
    print(f"{a.out}: {a.width}x{a.height} cells, {len(d['products'])} products")
    if a.list_out:
        with open(a.list_out, "w") as f:
            f.write(gen.random_list(d, a.list_size, random.Random(a.seed)))
        print(f"{a.list_out}: {a.list_size} items")


def _live(base, opt, speedup):
    horizon = math.ceil(max(base.total_time, opt.total_time))
    for T in range(horizon + 1):
        s = []
        for label, tl in (("LIST", base), ("OPT ", opt)):
            st = tl.state_at(T)
            s.append(f"{label} t={fmt_t(st['t'])} dist={st['distance']:6.0f}m picked={st['picked']:3d}/{len(tl.route.picks)}"
                     + (" DONE" if st["done"] else "     "))
        sys.stdout.write("\r" + " | ".join(s))
        sys.stdout.flush()
        time.sleep(1.0 / speedup)
    print()


def cmd_run(a):
    store = load_map(a.map)
    with open(a.list) as f:
        pids, warns = parse_shopping_list(f.read(), store)
    for w in warns:
        print("warning:", w, file=sys.stderr)
    if not pids:
        raise MapError("shopping list is empty")
    t0 = time.perf_counter()
    order = plan_order(store, pids, a.iters, a.time_limit, a.seed)
    opt = build_route(store, order)
    plan_s = time.perf_counter() - t0
    base = build_route(store, pids)
    btl, otl, s = compare(store, base, opt, _cfg(a))
    if a.log:
        for label, tl in (("LIST-ORDER", btl), ("OPTIMIZED", otl)):
            print(f"\n== {label} ==")
            for t, pid, k in tl.pick_done:
                print(f"  t={fmt_t(t)}  dist={tl.dist[k]:6.0f} m  picked {pid} {store.products[pid].name}")
    if a.live:
        _live(btl, otl, a.live_speedup)
    if a.steps_csv:
        with open(a.steps_csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["route", "step", "x", "y", "time_s", "distance_m", "items_picked"])
            w.writerows(steps_rows(btl, "list_order"))
            w.writerows(steps_rows(otl, "optimized"))
    if a.html:
        write_html(a.html, store, btl, otl, s)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(dict(s, optimized_order=order, planning_seconds=plan_s), f, indent=1)
    print(f"\nStore {store.name}: {s['items']} items (planned in {plan_s:.1f}s)")
    print(f"{'':22}{'list order':>12}{'optimized':>12}{'saving':>9}")
    print(f"{'time to prepare basket':22}{fmt_t(s['baseline_time_s']):>12}{fmt_t(s['optimized_time_s']):>12}{s['time_saving_pct']:>8.1f}%")
    print(f"{'distance covered':22}{s['baseline_distance_m']:>10.0f} m{s['optimized_distance_m']:>10.0f} m{s['distance_saving_pct']:>8.1f}%")
    print(f"(walk {a.walk_speed} m/s, {a.pick_time}s per pick; basket complete at "
          f"{fmt_t(btl.basket_complete_time)} vs {fmt_t(otl.basket_complete_time)} before the walk to checkout)")
    print("TARGET >30% time saving:", "MET" if s["time_saving_pct"] > 30 else "NOT MET")


def cmd_bench(a):
    rows = []
    for layout, w, h, lshape in [("aisles", 40, 30, False), ("aisles", 100, 60, True),
                                 ("islands", 80, 50, False), ("aisles", 200, 120, False)][:a.max_stores]:
        d = gen.generate_store(layout, w, h, None, a.seed, lshape)
        store = _store_from_dict(d)
        for k in a.items:
            sav, dsav, plan = [], [], 0.0
            for i in range(a.lists):
                rng = random.Random(a.seed * 1000 + i)
                pids = [p["id"] for p in rng.sample(d["products"], k)]
                t0 = time.perf_counter()
                opt = build_route(store, plan_order(store, pids, a.iters, a.time_limit, i))
                plan += time.perf_counter() - t0
                _, _, s = compare(store, build_route(store, pids), opt, _cfg(a))
                sav.append(s["time_saving_pct"]); dsav.append(s["distance_saving_pct"])
            rows.append((f"{layout}{'-L' if lshape else ''} {w}x{h} ({len(d['products'])} SKUs)", k,
                         statistics.mean(sav), min(sav), statistics.mean(dsav), plan / a.lists))
            print(f"{rows[-1][0]:36} items={k:3d}  time saving mean {rows[-1][2]:5.1f}%  worst {rows[-1][3]:5.1f}%"
                  f"  dist saving {rows[-1][4]:5.1f}%  plan {rows[-1][5]:.2f}s", flush=True)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="routeopt", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def sim_opts(q):
        q.add_argument("--walk-speed", type=float, default=1.0, help="m/s (default 1.0)")
        q.add_argument("--pick-time", type=float, default=8.0, help="seconds per item (default 8)")
        q.add_argument("--iters", type=int, default=200, help="local-search kicks")
        q.add_argument("--time-limit", type=float, default=5.0, help="optimizer budget, seconds")
        q.add_argument("--seed", type=int, default=0)

    g = sub.add_parser("generate", help="create a synthetic store (+ shopping list)")
    g.add_argument("--layout", choices=["aisles", "islands"], default="aisles")
    g.add_argument("--width", type=int, default=60)
    g.add_argument("--height", type=int, default=40)
    g.add_argument("--products", type=int, default=None)
    g.add_argument("--lshape", action="store_true", help="non-rectangular footprint")
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("-o", "--out", default="store.json")
    g.add_argument("--list-out"); g.add_argument("--list-size", type=int, default=25)
    g.set_defaults(fn=cmd_generate)

    r = sub.add_parser("run", help="optimize + simulate + compare against list order")
    r.add_argument("--map", required=True); r.add_argument("--list", required=True)
    r.add_argument("--html"); r.add_argument("--json"); r.add_argument("--steps-csv")
    r.add_argument("--log", action="store_true", help="print per-item KPIs")
    r.add_argument("--live", action="store_true", help="real-time KPI ticker in the terminal")
    r.add_argument("--live-speedup", type=float, default=30)
    sim_opts(r); r.set_defaults(fn=cmd_run)

    b = sub.add_parser("bench", help="savings across store layouts/sizes and list sizes")
    b.add_argument("--lists", type=int, default=10); b.add_argument("--max-stores", type=int, default=4)
    b.add_argument("--items", type=int, nargs="+", default=[10, 25, 50])
    sim_opts(b); b.set_defaults(fn=cmd_bench)

    a = p.parse_args(argv)
    try:
        return a.fn(a) or 0
    except (MapError, ValueError, OSError) as e:
        print("error:", e, file=sys.stderr)
        return 2
