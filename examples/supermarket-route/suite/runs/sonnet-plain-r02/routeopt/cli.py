from __future__ import annotations

import argparse
import statistics
import sys
import time

from .generator import generate_store, sample_list
from .model import Grid, Store, parse_shopping_list
from .optimizer import plan
from .simulate import Config, Timeline, animate, run_log, summary, write_csv


def _cfg_args(p):
    p.add_argument("--walk-speed", type=float, default=1.2, help="picker speed in m/s (default 1.2)")
    p.add_argument("--pick-time", type=float, default=8.0, help="seconds per item picked (default 8)")
    p.add_argument("--time-limit", type=float, default=2.0, help="optimiser time budget in s for large lists")
    p.add_argument("--seed", type=int, default=0)


def _solve(store, ids, args):
    grid = Grid(store)
    cfg = Config(args.walk_speed, args.pick_time, store.cell_size_m)
    t0 = time.time()
    opt, base = plan(store, grid, ids, args.time_limit, args.seed)
    solve_s = time.time() - t0
    return grid, cfg, opt, base, Timeline(opt, grid, store, cfg), Timeline(base, grid, store, cfg), solve_s


def cmd_generate(a):
    s = generate_store(a.width, a.height, a.products, a.layout, a.seed, a.transpose)
    s.save(a.out)
    print(f"wrote {a.out}: {s.width}x{s.height} cells, {len(s.products)} products")


def cmd_sample(a):
    s = Store.load(a.store)
    with open(a.out, "w") as f:
        for pid in sample_list(s, a.n, a.seed):
            f.write(f"{pid}:{s.products[pid].name}\n")
    print(f"wrote {a.out}: {a.n} items")


def _load(a):
    store = Store.load(a.store)
    with open(a.list) as f:
        ids = parse_shopping_list(f.read(), store)
    if not ids:
        sys.exit("shopping list is empty")
    return store, ids


def cmd_optimize(a):
    store, ids = _load(a)
    grid, cfg, opt, base, otl, btl, solve_s = _solve(store, ids, a)
    print(f"{store.name}: {store.width}x{store.height}, {len(ids)} items, solved in {solve_s:.2f}s\n")
    print("Optimized pick order:")
    for i, pid in enumerate(opt.order, 1):
        x, y = grid.xy(opt.stop_cells[i - 1])
        print(f"  {i:>3}. {pid}  {store.products[pid].name:<20} stand at ({x},{y})")
    print()
    print(summary(otl, btl, len(ids))[0])


def cmd_simulate(a):
    store, ids = _load(a)
    grid, cfg, opt, base, otl, btl, solve_s = _solve(store, ids, a)
    if a.animate:
        animate(store, grid, otl, btl, a.speed, a.fps, a.view)
    else:
        run_log(store, grid, otl, btl)
    if a.csv:
        write_csv(a.csv, {"optimized": otl, "list": btl})
        print(f"\nstep log written to {a.csv}")
    print()
    text, ts, ds = summary(otl, btl, len(ids))
    print(text)
    print(f"\n=> basket ready {ts:.1%} sooner with the optimized route "
          f"({'meets' if ts > 0.30 else 'does NOT meet'} the 30% target)")


def cmd_benchmark(a):
    scenarios = [("small", 50, 35, 150, 10), ("medium", 90, 60, 500, 25),
                 ("large", 160, 100, 1500, 50), ("huge", 260, 160, 3000, 80)]
    if a.quick:
        scenarios = scenarios[:3]
    print(f"{'scenario':<8}{'layout':<8}{'size':>9}{'items':>6}{'list m':>9}{'opt m':>8}"
          f"{'list time':>10}{'opt time':>9}{'time saved':>11}{'dist saved':>11}{'solve s':>8}")
    allts = []
    for name, w, h, prods, items in scenarios:
        for layout in ("aisles", "islands"):
            for seed in range(a.runs):
                store = generate_store(w, h, prods, layout, seed, transpose=bool(seed % 2))
                ids = sample_list(store, items, seed + 100)
                a.seed = seed
                grid, cfg, opt, base, otl, btl, solve_s = _solve(store, ids, a)
                ts = 1 - otl.finish_time / btl.finish_time
                ds = 1 - otl.distance / btl.distance
                allts.append(ts)
                print(f"{name:<8}{layout:<8}{store.width}x{store.height:<4}{items:>6}{btl.distance:>9.0f}{otl.distance:>8.0f}"
                      f"{btl.finish_time / 60:>9.1f}m{otl.finish_time / 60:>8.1f}m{ts:>11.1%}{ds:>11.1%}{solve_s:>8.1f}", flush=True)
    print(f"\nruns: {len(allts)}  mean time saved: {statistics.mean(allts):.1%}  "
          f"min: {min(allts):.1%}  all > 30%: {all(t > 0.30 for t in allts)}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="routeopt", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("generate", help="create a synthetic store map")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--width", type=int, default=80)
    p.add_argument("--height", type=int, default=50)
    p.add_argument("--products", type=int, default=300)
    p.add_argument("--layout", choices=["aisles", "islands"], default="aisles")
    p.add_argument("--transpose", action="store_true")
    p.add_argument("--seed", type=int, default=0)
    p.set_defaults(fn=cmd_generate)

    p = sub.add_parser("sample-list", help="draw a random shopping list from a map")
    p.add_argument("store")
    p.add_argument("-n", type=int, default=20)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("-o", "--out", required=True)
    p.set_defaults(fn=cmd_sample)

    for name, fn, h in (("optimize", cmd_optimize, "print the optimized route and KPI comparison"),
                        ("simulate", cmd_simulate, "simulate both routes step by step with live KPIs")):
        p = sub.add_parser(name, help=h)
        p.add_argument("store")
        p.add_argument("list", help="shopping list file, one 'id:short name' per line")
        _cfg_args(p)
        if name == "simulate":
            p.add_argument("--animate", action="store_true", help="live ASCII animation in the terminal")
            p.add_argument("--speed", type=float, default=30.0, help="simulated seconds per real second")
            p.add_argument("--fps", type=int, default=12)
            p.add_argument("--view", choices=["both", "optimized", "list"], default="both")
            p.add_argument("--csv", help="write every step of both routes to this CSV")
        p.set_defaults(fn=fn)

    p = sub.add_parser("benchmark", help="optimized vs list-order over many generated stores")
    p.add_argument("--runs", type=int, default=3, help="seeds per scenario/layout")
    p.add_argument("--quick", action="store_true", help="skip the huge store")
    _cfg_args(p)
    p.set_defaults(fn=cmd_benchmark)

    a = ap.parse_args(argv)
    a.fn(a)
