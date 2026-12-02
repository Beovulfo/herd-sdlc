"""Command line interface.

    python -m basket_router generate  --out examples/big_store.json
    python -m basket_router route     --map examples/big_store.json --list examples/basket.txt
    python -m basket_router benchmark --map examples/big_store.json --baskets 50
"""

from __future__ import annotations

import argparse
import json
import sys

from .benchmark import run_benchmark, summarise, write_csv
from .generator import generate_store
from .planner import plan_list_order, plan_optimised
from .simulator import SimEvent, simulate
from .store import MapError, StoreMap, load_shopping_list, resolve_items


def _clock(seconds: float) -> str:
    seconds = int(round(seconds))
    return f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"


def cmd_generate(args: argparse.Namespace) -> int:
    data = generate_store(
        width=args.width,
        height=args.height,
        n_products=args.products,
        cell_size_m=args.cell_size,
        pillars=args.pillars,
        seed=args.seed,
    )
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    print(f"wrote {args.out}: {args.width}x{args.height} cells, {len(data['products'])} products")
    return 0


def _run_route(store, route, args, trace):
    print(f"\n=== {route.name.upper()} route ===")

    def on_event(event: SimEvent) -> None:
        k = event.kpis
        if trace is not None and event.kind in ("step", "start"):
            trace.append({
                "route": route.name, "event": event.kind,
                "t_s": round(k.time_to_prepare_basket_s, 2),
                "distance_m": round(k.distance_covered_m, 2),
                "cell": list(event.cell),
            })
        if event.kind == "pick" and not args.quiet:
            print(
                f"  [{_clock(k.time_to_prepare_basket_s)}] {k.distance_covered_m:8.1f} m  "
                f"{k.items_picked:>3}/{k.items_total}  picked {event.product.id} {event.product.short_name}"
            )
        if event.kind == "ready":
            print(
                f"  READY at checkout  time-to-prepare-basket={_clock(k.time_to_prepare_basket_s)} "
                f"({k.time_to_prepare_basket_s:.1f} s)  distance-covered={k.distance_covered_m:.1f} m"
            )

    return simulate(
        store, route,
        walk_speed_mps=args.walk_speed,
        pick_time_s=args.pick_time,
        realtime_factor=args.realtime,
        on_event=on_event,
    )


def cmd_route(args: argparse.Namespace) -> int:
    store = StoreMap.from_json(args.map)
    items = load_shopping_list(args.list)
    products, warnings = resolve_items(store, items)
    print(f"store: {store.name} ({store.width}x{store.height} cells, {store.cell_size_m} m/cell)")
    print(f"basket: {len(products)} products")
    for w in warnings:
        print(f"warning: {w}")
    if not products:
        print("empty basket, nothing to do")
        return 0

    trace = [] if args.trace else None
    baseline = plan_list_order(store, products)
    optimised = plan_optimised(store, products, seed=args.seed, ils_iterations=args.ils_iterations)
    kb = _run_route(store, baseline, args, trace)
    ko = _run_route(store, optimised, args, trace)

    time_saving = 100.0 * (kb.time_to_prepare_basket_s - ko.time_to_prepare_basket_s) / kb.time_to_prepare_basket_s
    dist_saving = 100.0 * (kb.distance_covered_m - ko.distance_covered_m) / kb.distance_covered_m
    print("\n=== comparison ===")
    print(f"{'KPI':<28}{'list-order':>14}{'optimised':>14}{'saving':>10}")
    print(f"{'time-to-prepare-basket (s)':<28}{kb.time_to_prepare_basket_s:>14.1f}"
          f"{ko.time_to_prepare_basket_s:>14.1f}{time_saving:>9.1f}%")
    print(f"{'distance-covered (m)':<28}{kb.distance_covered_m:>14.1f}"
          f"{ko.distance_covered_m:>14.1f}{dist_saving:>9.1f}%")
    verdict = "MEETS" if time_saving >= args.target else "BELOW"
    print(f"time saving {time_saving:.1f}% {verdict} the {args.target:.0f}% target")

    if trace is not None:
        with open(args.trace, "w", encoding="utf-8") as fh:
            json.dump(trace, fh)
        print(f"step trace written to {args.trace} ({len(trace)} events)")
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    store = StoreMap.from_json(args.map)
    print(f"store: {store.name}; {args.baskets} random baskets of {args.min_items}-{args.max_items} items")

    def progress(trial: int, r) -> None:
        if not args.quiet:
            print(f"  basket {trial + 1:>3}: {r.basket_size:>3} items  "
                  f"time {r.time_list_s:7.0f}s -> {r.time_opt_s:7.0f}s  "
                  f"saving {r.time_saving_pct:5.1f}%  (distance {r.distance_saving_pct:5.1f}%)")

    results = run_benchmark(
        store,
        baskets=args.baskets,
        min_items=args.min_items,
        max_items=args.max_items,
        seed=args.seed,
        walk_speed_mps=args.walk_speed,
        pick_time_s=args.pick_time,
        ils_iterations=args.ils_iterations,
        on_basket=progress,
    )
    s = summarise(results, args.target)
    print("\n=== summary ===")
    print(f"baskets:                      {s['baskets']}")
    print(f"time saving mean / median:    {s['time_saving_mean_pct']:.1f}% / {s['time_saving_median_pct']:.1f}%")
    print(f"time saving min / max:        {s['time_saving_min_pct']:.1f}% / {s['time_saving_max_pct']:.1f}%")
    print(f"aggregate time saving:        {s['aggregate_time_saving_pct']:.1f}%")
    print(f"distance saving mean:         {s['distance_saving_mean_pct']:.1f}%")
    print(f"baskets >= {args.target:.0f}% time saving (vs list order): "
          f"{s['baskets_meeting_target']}/{s['baskets']}")
    print("-- stronger baseline: list sorted by shelf position (serpentine) --")
    print(f"time saving mean / min:       {s['vs_sorted_time_saving_mean_pct']:.1f}% / "
          f"{s['vs_sorted_time_saving_min_pct']:.1f}%")
    print(f"baskets >= {args.target:.0f}% time saving (vs sorted): "
          f"{s['vs_sorted_baskets_meeting_target']}/{s['baskets']}")
    if args.csv:
        write_csv(results, args.csv)
        print(f"per-basket results written to {args.csv}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="basket_router", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="write a synthetic big-box supermarket map")
    g.add_argument("--width", type=int, default=240, help="grid columns (cells)")
    g.add_argument("--height", type=int, default=160, help="grid rows (cells)")
    g.add_argument("--products", type=int, default=3000)
    g.add_argument("--cell-size", type=float, default=0.5, help="metres per cell")
    g.add_argument("--pillars", type=int, default=0)
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--out", required=True)
    g.set_defaults(func=cmd_generate)

    def add_sim_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--walk-speed", type=float, default=1.2, help="walking speed, m/s")
        p.add_argument("--pick-time", type=float, default=4.0, help="seconds per item picked")
        p.add_argument("--ils-iterations", type=int, default=200, help="optimiser refinement iterations")
        p.add_argument("--seed", type=int, default=0)
        p.add_argument("--target", type=float, default=30.0, help="required time saving, %%")

    r = sub.add_parser("route", help="simulate list-order vs optimised route for one shopping list")
    r.add_argument("--map", required=True)
    r.add_argument("--list", required=True, help="shopping list: lines 'id:short name' (or .json)")
    r.add_argument("--realtime", type=float, default=None,
                   help="sleep so simulated time runs N times faster than real time (e.g. 60)")
    r.add_argument("--quiet", action="store_true", help="suppress per-pick lines")
    r.add_argument("--trace", default=None, help="write step-by-step JSON trace to this file")
    add_sim_args(r)
    r.set_defaults(func=cmd_route)

    b = sub.add_parser("benchmark", help="compare routes over many random baskets")
    b.add_argument("--map", required=True)
    b.add_argument("--baskets", type=int, default=50)
    b.add_argument("--min-items", type=int, default=10)
    b.add_argument("--max-items", type=int, default=40)
    b.add_argument("--csv", default=None)
    b.add_argument("--quiet", action="store_true")
    add_sim_args(b)
    b.set_defaults(func=cmd_benchmark)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (MapError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
