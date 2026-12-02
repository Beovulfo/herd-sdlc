"""Command line: generate a store, run one shopping list, or benchmark many."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .generate import generate_store
from .planner import Route, plan_routes
from .simulate import BasketSimulator, Event, SimResult, saving_pct
from .store import Store, parse_shopping_list


def _fmt_time(s: float) -> str:
    m, sec = divmod(s, 60)
    return f"{int(m):02d}:{sec:05.2f}"


def _live_printer(store: Store, quiet: bool):
    state = {"moves": 0}

    def on_event(ev: Event) -> None:
        if quiet:
            return
        if ev.kind == "pick":
            print(
                f"  t={_fmt_time(ev.t_s)}  picked {ev.product_id:<8} "
                f"dist={ev.distance_m:7.1f} m  picked {ev.picked}  left {ev.remaining}"
            )
        elif ev.kind == "ready":
            print(f"  t={_fmt_time(ev.t_s)}  basket ready at checkout  dist={ev.distance_m:.1f} m")
        else:
            state["moves"] += 1

    return on_event


def _simulate(label: str, route: Route, sim: BasketSimulator, store: Store, realtime: float, quiet: bool) -> SimResult:
    print(f"\n== Simulating {label} route ({len(route.picks)} items) ==")
    return sim.run(route, on_event=_live_printer(store, quiet), realtime=realtime)


def cmd_generate(args: argparse.Namespace) -> int:
    data = generate_store(
        seed=args.seed, width=args.width, height=args.height,
        n_products=args.products, gap_every=args.gap_every,
        islands=args.islands, pillars=args.pillars,
    )
    Path(args.out).write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(f"wrote {args.out}: {len(data['products'])} products on a "
          f"{args.width}x{args.height} grid ({args.width * 0.5:.0f} x {args.height * 0.5:.0f} m)")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    store = Store.load(args.store)
    text = sys.stdin.read() if args.list == "-" else Path(args.list).read_text(encoding="utf-8")
    products = parse_shopping_list(text, store)
    sim = BasketSimulator(store, walk_speed_mps=args.walk_speed, pick_time_s=args.pick_time)

    baseline, optimized = plan_routes(store, products)
    base_res = _simulate("list-order", baseline, sim, store, args.realtime, args.quiet)
    opt_res = _simulate("optimized", optimized, sim, store, args.realtime, args.quiet)

    t_saving = saving_pct(base_res.time_to_prepare_s, opt_res.time_to_prepare_s)
    d_saving = saving_pct(base_res.distance_m, opt_res.distance_m)
    print(f"\nStore: {store.name}   items: {len(products)}   walk {args.walk_speed} m/s, "
          f"pick {args.pick_time} s/item")
    print(f"Planning time (optimizer): {optimized.planning_time_s * 1000:.0f} ms")
    print("-" * 64)
    print(f"{'KPI':<24}{'list-order':>14}{'optimized':>14}{'saving':>10}")
    print(f"{'time-to-prepare (s)':<24}{base_res.time_to_prepare_s:>14.1f}"
          f"{opt_res.time_to_prepare_s:>14.1f}{t_saving:>9.1f}%")
    print(f"{'distance-covered (m)':<24}{base_res.distance_m:>14.1f}"
          f"{opt_res.distance_m:>14.1f}{d_saving:>9.1f}%")
    print(f"{'walking time (s)':<24}{base_res.walk_time_s:>14.1f}{opt_res.walk_time_s:>14.1f}")
    print("-" * 64)
    print("optimized pick order: " + " > ".join(p.id for p in optimized.picks))

    if args.trace:
        trace = {
            "store": store.name,
            "walk_speed_mps": args.walk_speed,
            "pick_time_s": args.pick_time,
            "list_order": base_res.to_dict(),
            "optimized": opt_res.to_dict(),
            "time_saving_pct": t_saving,
            "distance_saving_pct": d_saving,
        }
        Path(args.trace).write_text(json.dumps(trace, indent=1), encoding="utf-8")
        print(f"trace written to {args.trace}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="routeopt", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="generate a synthetic supermarket map")
    g.add_argument("--out", required=True)
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--width", type=int, default=60, help="grid columns (cell = 0.5 m)")
    g.add_argument("--height", type=int, default=40, help="grid rows (cell = 0.5 m)")
    g.add_argument("--products", type=int, default=200)
    g.add_argument("--gap-every", type=int, default=14)
    g.add_argument("--islands", type=int, default=6)
    g.add_argument("--pillars", type=int, default=12)
    g.set_defaults(func=cmd_generate)

    r = sub.add_parser("run", help="plan and simulate one shopping list")
    r.add_argument("--store", required=True, help="store map JSON")
    r.add_argument("--list", required=True, help="shopping list file ('id:short name' per line), or -")
    r.add_argument("--walk-speed", type=float, default=1.2, help="m/s")
    r.add_argument("--pick-time", type=float, default=6.0, help="seconds per item")
    r.add_argument("--realtime", type=float, default=0.0,
                   help="pace the simulation at N x real time (0 = as fast as possible)")
    r.add_argument("--trace", help="write the full step-by-step trace to this JSON file")
    r.add_argument("--quiet", action="store_true", help="no per-pick log")
    r.set_defaults(func=cmd_run)

    b = sub.add_parser("bench", help="benchmark optimized vs list-order on random stores")
    b.add_argument("--stores", type=int, default=30)
    b.add_argument("--items", type=int, nargs="+", default=[10, 20, 30, 40])
    b.add_argument("--width", type=int, default=60)
    b.add_argument("--height", type=int, default=40)
    b.add_argument("--products", type=int, default=200)
    b.add_argument("--walk-speed", type=float, default=1.2)
    b.add_argument("--pick-times", type=float, nargs="+", default=[0.0, 3.0, 6.0, 10.0])
    b.add_argument("--seed", type=int, default=1000)
    b.set_defaults(func=cmd_bench)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:  # bad map, unknown product id, missing file...
        print(f"error: {exc}", file=sys.stderr)
        return 2


def cmd_bench(args: argparse.Namespace) -> int:
    from .benchmark import run_benchmark, print_report

    rows = run_benchmark(
        n_stores=args.stores, item_counts=args.items, width=args.width, height=args.height,
        n_products=args.products, walk_speed=args.walk_speed, pick_times=args.pick_times,
        seed0=args.seed,
    )
    print_report(rows, args.pick_times, args.items)
    return 0
