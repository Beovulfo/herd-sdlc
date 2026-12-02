"""Command line interface.

  python -m supermarket_route compare --map examples/demo_store.json \
         --order examples/demo_order.json [--realtime --speed 20]
  python -m supermarket_route random-store --seed 7 --width 120 --height 90 \
         --cell 1.0 --out big.json --order-out big_order.json --items 25
  python -m supermarket_route benchmark --scenarios 20
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from .layouts import random_order, random_store
from .pathing import PathFinder
from .planner import Comparison, Plan, build_plans
from .simulator import Event, Simulator
from .store import Store, parse_order

TICK_EVERY_M = 10.0


def _event_printer(verbose: bool):
    state = {"next_tick": TICK_EVERY_M}

    def on_event(ev: Event) -> None:
        if ev.kind == "pick":
            print(
                f"  t={ev.t:7.1f}s  PICK  {ev.product.id} {ev.product.name:<18} "
                f"at {ev.cell}  dist={ev.distance_m:7.1f}m"
            )
        elif ev.kind == "ready":
            print(f"  t={ev.t:7.1f}s  READY basket at checkout {ev.cell}  dist={ev.distance_m:7.1f}m")
        elif verbose and ev.distance_m >= state["next_tick"]:
            print(f"  t={ev.t:7.1f}s  KPI   dist={ev.distance_m:7.1f}m  pos={ev.cell}")
            state["next_tick"] += TICK_EVERY_M

    return on_event


def _run_plan(sim: Simulator, plan: Plan, verbose: bool, realtime: bool, speed: float):
    print(f"\n== {plan.label.upper()} route ({len(plan.stops)} items) ==")
    kpis = sim.run(plan.stops, on_event=_event_printer(verbose), realtime=realtime, speed=speed)
    print(
        f"  KPI time-to-prepare-basket = {kpis.time_to_prepare_s:7.1f} s"
        f"   distance-covered = {kpis.distance_m:7.1f} m"
    )
    return kpis


def _print_summary(cmp: Comparison, base_kpis, opt_kpis, target: float) -> None:
    saving_t = 100.0 * (base_kpis.time_to_prepare_s - opt_kpis.time_to_prepare_s) / base_kpis.time_to_prepare_s
    saving_d = 100.0 * (base_kpis.distance_m - opt_kpis.distance_m) / base_kpis.distance_m
    print("\n== SUMMARY ==")
    print(f"{'':<14}{'time-to-prepare':>18}{'distance':>14}")
    print(f"{'list-order':<14}{base_kpis.time_to_prepare_s:>15.1f} s{base_kpis.distance_m:>11.1f} m")
    print(f"{'optimized':<14}{opt_kpis.time_to_prepare_s:>15.1f} s{opt_kpis.distance_m:>11.1f} m")
    print(f"{'saving':<14}{saving_t:>16.1f} %{saving_d:>12.1f} %")
    status = "PASS" if saving_t >= target else "NOT MET"
    print(f"Target: >= {target:.0f}% time saving -> {status}")


def cmd_compare(args: argparse.Namespace) -> int:
    store = Store.load(args.map)
    entries = json.loads(Path(args.order).read_text(encoding="utf-8"))
    if isinstance(entries, dict):
        entries = entries["items"]
    products = parse_order(store, entries)

    pf = PathFinder(store)
    sim = Simulator(store, pf, walk_speed_mps=args.walk_speed, pick_time_s=args.pick_time)
    cmp = build_plans(store, pf, sim, products)

    print(f"Store: {store.name}  ({store.width}x{store.height} cells, {store.cell_size_m} m/cell)")
    print(f"Basket: {len(products)} products")
    base = _run_plan(sim, cmp.baseline, args.verbose, args.realtime, args.speed)
    opt = _run_plan(sim, cmp.optimized, args.verbose, args.realtime, args.speed)
    _print_summary(cmp, base, opt, args.target)
    return 0


def cmd_random_store(args: argparse.Namespace) -> int:
    store = random_store(args.seed, args.width, args.height, args.cell)
    Path(args.out).write_text(json.dumps(store.to_dict(), indent=1), encoding="utf-8")
    print(f"wrote {args.out}: {len(store.products)} localised products")
    if args.order_out:
        rng = random.Random(args.seed)
        order = random_order(store, rng, min(args.items, len(store.products)))
        Path(args.order_out).write_text(json.dumps(order, indent=1), encoding="utf-8")
        print(f"wrote {args.order_out}: {len(order)} items")
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    from .benchmark import run_benchmark

    return run_benchmark(args.scenarios, args.seed, args.walk_speed, args.pick_time, args.target)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="supermarket_route")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("compare", help="simulate list-order vs optimised route")
    c.add_argument("--map", required=True)
    c.add_argument("--order", required=True)
    c.add_argument("--walk-speed", type=float, default=1.2, help="m/s")
    c.add_argument("--pick-time", type=float, default=4.0, help="s per product")
    c.add_argument("--realtime", action="store_true", help="sleep between steps")
    c.add_argument("--speed", type=float, default=1.0, help="real-time multiplier")
    c.add_argument("--verbose", action="store_true", help="print KPI ticks every 10 m")
    c.add_argument("--target", type=float, default=30.0, help="required time saving %%")
    c.set_defaults(func=cmd_compare)

    r = sub.add_parser("random-store", help="generate a random store map")
    r.add_argument("--seed", type=int, default=1)
    r.add_argument("--width", type=float, default=60.0, help="m")
    r.add_argument("--height", type=float, default=40.0, help="m")
    r.add_argument("--cell", type=float, default=0.5, help="m per grid cell")
    r.add_argument("--out", required=True)
    r.add_argument("--order-out")
    r.add_argument("--items", type=int, default=20)
    r.set_defaults(func=cmd_random_store)

    b = sub.add_parser("benchmark", help="many random stores: list-order vs optimised")
    b.add_argument("--scenarios", type=int, default=20)
    b.add_argument("--seed", type=int, default=2026)
    b.add_argument("--walk-speed", type=float, default=1.2)
    b.add_argument("--pick-time", type=float, default=4.0)
    b.add_argument("--target", type=float, default=30.0)
    b.set_defaults(func=cmd_benchmark)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
