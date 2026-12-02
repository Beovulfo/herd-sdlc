"""Command line: generate a store map, plan/simulate one basket, or benchmark many baskets.

  python3 -m supermarket_route generate --out data/store.json --width-m 60 --height-m 40
  python3 -m supermarket_route basket   --map data/store.json --size 25 --out data/basket.txt
  python3 -m supermarket_route route    --map data/store.json --list data/basket.txt --live
  python3 -m supermarket_route benchmark --map data/store.json --baskets 30 --size 25
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

from .basket import parse_shopping_list, resolve_basket
from .generator import generate_store
from .pathing import WalkDistances
from .planner import plan_list_order, plan_optimized
from .simulator import RouteResult, Snapshot, run_route
from .store import WALL, Store

TARGET_SAVING = 0.30


def _saving(base: float, opt: float) -> float:
    return (base - opt) / base if base > 0 else 0.0


def _live_printer(store: Store, tag: str, every: int):
    counter = {"n": 0}

    def on_step(snap: Snapshot) -> None:
        if snap.event == "step":
            counter["n"] += 1
            if counter["n"] % every:
                return
        x, y = store.xy(snap.cell)
        what = {"step": f"-> {snap.next_stop}",
                "pick": f"picked {snap.next_stop}",
                "done": "basket ready"}[snap.event]
        print(f"  [{tag:<10}] t={snap.t_s:7.1f}s  walked={snap.distance_m:7.1f}m  "
              f"picked={snap.picked:>3}/{snap.total_picks:<3} at=({x:>3},{y:>3})  {what}")
    return on_step


def _print_comparison(base: RouteResult, opt: RouteResult) -> None:
    rows = [
        ("time-to-prepare-basket", base.time_to_prepare_s, opt.time_to_prepare_s, "s"),
        ("distance-covered", base.distance_m, opt.distance_m, "m"),
        ("walking time", base.walk_time_s, opt.walk_time_s, "s"),
    ]
    print(f"\n{'KPI':<26}{'list-order':>14}{'optimized':>14}{'saving':>10}")
    print("-" * 64)
    for label, b, o, unit in rows:
        print(f"{label:<26}{b:>12.1f} {unit}{o:>12.1f} {unit}{_saving(b, o) * 100:>8.1f}%")
    print(f"{'pick time (same both)':<26}{base.pick_time_s:>12.1f} s{opt.pick_time_s:>12.1f} s")
    t_sav = _saving(base.time_to_prepare_s, opt.time_to_prepare_s)
    verdict = "MET" if t_sav > TARGET_SAVING else "NOT MET"
    print(f"\nTime-to-prepare saving: {t_sav * 100:.1f}%  (target > {TARGET_SAVING * 100:.0f}%: {verdict})")


def _draw(store: Store, base: RouteResult, opt: RouteResult) -> None:
    if store.width > 250:
        print("(map too wide to draw)")
        return
    b_set, o_set = set(base.trail), set(opt.trail)
    print("\nLegend: '+' list-order only, '*' optimized only, 'X' both, '#' shelf/wall, E entrance, K checkout")
    for y, row in enumerate(store.rows):
        out = []
        for x, ch in enumerate(row):
            i = y * store.width + x
            b, o = i in b_set, i in o_set
            if b and o:
                out.append("X")
            elif b:
                out.append("+")
            elif o:
                out.append("*")
            else:
                out.append(ch)
        print("".join(out))


def _write_trace(path: str, store: Store, results: list) -> None:
    data = {"store": store.name, "cell_size_m": store.cell_size_m, "routes": {}}
    for r in results:
        data["routes"][r.name] = {
            "time_to_prepare_s": r.time_to_prepare_s,
            "distance_m": r.distance_m,
            "picks": [{"t_s": t, "distance_m": d, "product": lbl} for t, d, lbl in r.picks],
            "trail": [list(store.xy(c)) for c in r.trail],
        }
    Path(path).write_text(json.dumps(data), encoding="utf-8")


def cmd_generate(args) -> int:
    data = generate_store(args.width_m, args.height_m, cell_m=args.cell_m,
                          layout=args.layout, seed=args.seed, fill=args.fill)
    Path(args.out).write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(f"wrote {args.out}: {len(data['grid'][0])}x{len(data['grid'])} cells, "
          f"{len(data['products'])} products, layout={args.layout}")
    return 0


def cmd_basket(args) -> int:
    store = Store.load(args.map)
    rng = random.Random(args.seed)
    pool = sorted(store.products)
    chosen = rng.sample(pool, min(args.size, len(pool)))
    lines = [f"{pid}:{store.products[pid].name}" for pid in chosen]
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {args.out} with {len(lines)} products")
    return 0


def cmd_route(args) -> int:
    store = Store.load(args.map)
    entries = parse_shopping_list(Path(args.list).read_text(encoding="utf-8"))
    items, unknown = resolve_basket(store, entries)
    if unknown and not args.skip_unknown:
        print(f"error: unknown product ids: {', '.join(unknown)} (use --skip-unknown to ignore)",
              file=sys.stderr)
        return 2
    if not items:
        print("error: no known products in the shopping list", file=sys.stderr)
        return 2

    dist = WalkDistances(store, cache_size=args.cache)
    t0 = time.perf_counter()
    base_plan = plan_list_order(store, dist, items)
    opt_plan = plan_optimized(store, dist, items, iterations=args.iterations, seed=args.seed)
    plan_s = time.perf_counter() - t0

    w_m = store.width * store.cell_size_m
    h_m = store.height * store.cell_size_m
    print(f"Store '{store.name}': {w_m:g} x {h_m:g} m ({store.width} x {store.height} cells), "
          f"{len(store.products)} products")
    print(f"Basket: {len(items)} products. Route planning took {plan_s:.2f} s "
          f"({dist.bfs_runs} distance fields computed)")
    print(f"Walk speed {args.walk_speed} m/s, pick time {args.pick_time} s per product")

    kw = dict(walk_speed_mps=args.walk_speed, pick_time_s=args.pick_time, pace=args.pace)
    print("\nSimulating list-order route...")
    base = run_route(store, dist, base_plan,
                     on_step=_live_printer(store, "list-order", args.every) if args.live else None, **kw)
    print("Simulating optimized route...")
    opt = run_route(store, dist, opt_plan,
                    on_step=_live_printer(store, "optimized", args.every) if args.live else None, **kw)

    _print_comparison(base, opt)
    print("\nOptimized order: " + " -> ".join(s.label for s in opt_plan.stops))
    if args.draw:
        _draw(store, base, opt)
    if args.trace:
        _write_trace(args.trace, store, [base, opt])
        print(f"trace written to {args.trace}")
    return 0


def cmd_benchmark(args) -> int:
    store = Store.load(args.map)
    rng = random.Random(args.seed)
    pool = list(store.products.values())
    dist = WalkDistances(store, cache_size=args.cache)
    t_sav, d_sav, plan_ms = [], [], []
    tot_base = tot_opt = 0.0
    for k in range(args.baskets):
        items = rng.sample(pool, min(args.size, len(pool)))
        t0 = time.perf_counter()
        bp = plan_list_order(store, dist, items)
        op = plan_optimized(store, dist, items, iterations=args.iterations, seed=args.seed + k)
        plan_ms.append((time.perf_counter() - t0) * 1000)
        kw = dict(walk_speed_mps=args.walk_speed, pick_time_s=args.pick_time)
        b = run_route(store, dist, bp, **kw)
        o = run_route(store, dist, op, **kw)
        ts = _saving(b.time_to_prepare_s, o.time_to_prepare_s)
        ds = _saving(b.distance_m, o.distance_m)
        t_sav.append(ts)
        d_sav.append(ds)
        tot_base += b.time_to_prepare_s
        tot_opt += o.time_to_prepare_s
        print(f"basket {k + 1:>3}: list {b.time_to_prepare_s:7.1f}s -> opt {o.time_to_prepare_s:7.1f}s "
              f"(time -{ts * 100:5.1f}%, distance -{ds * 100:5.1f}%)  planning {plan_ms[-1]:6.0f} ms")

    print(f"\n{args.baskets} baskets of {args.size} products on '{store.name}' "
          f"({store.width * store.cell_size_m:g} x {store.height * store.cell_size_m:g} m)")
    print(f"time-to-prepare saving: mean {statistics.mean(t_sav) * 100:.1f}%, "
          f"median {statistics.median(t_sav) * 100:.1f}%, "
          f"min {min(t_sav) * 100:.1f}%, max {max(t_sav) * 100:.1f}%")
    print(f"distance saving:        mean {statistics.mean(d_sav) * 100:.1f}%, "
          f"median {statistics.median(d_sav) * 100:.1f}%")
    print(f"aggregate time saving (sum over baskets): {_saving(tot_base, tot_opt) * 100:.1f}%")
    above = sum(1 for s in t_sav if s > TARGET_SAVING)
    print(f"baskets above the {TARGET_SAVING * 100:.0f}% target: {above}/{args.baskets}")
    print(f"planning time per basket: median {statistics.median(plan_ms):.0f} ms, max {max(plan_ms):.0f} ms")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="supermarket_route", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--walk-speed", type=float, default=1.2, help="walking speed, m/s")
        sp.add_argument("--pick-time", type=float, default=4.0, help="seconds per product picked")
        sp.add_argument("--iterations", type=int, default=300, help="solver perturbation budget")
        sp.add_argument("--seed", type=int, default=1)
        sp.add_argument("--cache", type=int, default=256, help="distance fields kept in memory")

    g = sub.add_parser("generate", help="generate a synthetic store map (JSON)")
    g.add_argument("--out", required=True)
    g.add_argument("--width-m", type=float, default=60)
    g.add_argument("--height-m", type=float, default=40)
    g.add_argument("--cell-m", type=float, default=0.5)
    g.add_argument("--layout", choices=["aisles", "L", "islands"], default="aisles")
    g.add_argument("--fill", type=float, default=1.0, help="fraction of shelf cells that hold a product")
    g.add_argument("--seed", type=int, default=7)
    g.set_defaults(func=cmd_generate)

    b = sub.add_parser("basket", help="write a random shopping list for a map")
    b.add_argument("--map", required=True)
    b.add_argument("--size", type=int, default=25)
    b.add_argument("--seed", type=int, default=3)
    b.add_argument("--out", required=True)
    b.set_defaults(func=cmd_basket)

    r = sub.add_parser("route", help="plan and simulate one basket, compare with list order")
    r.add_argument("--map", required=True)
    r.add_argument("--list", required=True, help="shopping list, one 'id:short name' per line")
    r.add_argument("--skip-unknown", action="store_true")
    r.add_argument("--live", action="store_true", help="print KPIs while the picker walks")
    r.add_argument("--every", type=int, default=25, help="with --live: print every N steps (cells)")
    r.add_argument("--pace", type=float, default=0.0,
                   help="with --live: simulated seconds per real second (0 = as fast as possible)")
    r.add_argument("--draw", action="store_true", help="print the map with both routes")
    r.add_argument("--trace", help="write both simulated routes to this JSON file")
    common(r)
    r.set_defaults(func=cmd_route)

    m = sub.add_parser("benchmark", help="compare routes over many random baskets")
    m.add_argument("--map", required=True)
    m.add_argument("--baskets", type=int, default=30)
    m.add_argument("--size", type=int, default=25)
    common(m)
    m.set_defaults(func=cmd_benchmark)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
