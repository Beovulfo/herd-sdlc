"""Command-line interface.

  python -m route_optimizer generate --out store.json [--width-m 100 --height-m 70]
  python -m route_optimizer compare  --map store.json --list list.txt [--realtime 60] [--trace]
  python -m route_optimizer bench    --map store.json --items 20 --trials 30
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from .generate import make_and_write
from .pipeline import TARGET_TIME_SAVING_PCT, Comparison, compare_routes
from .simulator import SimParams, Snapshot
from .store import load_store, parse_shopping_list
from .visualize import render_svg

LIVE_EVERY_S = 60.0  # live KPI line every simulated minute


def _fmt_time(s: float) -> str:
    m, sec = divmod(int(round(s)), 60)
    return f"{m:02d}:{sec:02d}"


def _live_printer(label: str, store, total_items: int):
    state = {"bucket": -1}

    def on_snapshot(snap: Snapshot) -> None:
        bucket = int(snap.t_s // LIVE_EVERY_S)
        if snap.event == "start":
            print(f"[{label:<11}] {_fmt_time(snap.t_s)}  START at entrance")
        elif snap.event == "pick":
            name = store.products[snap.product_id].short_name
            print(
                f"[{label:<11}] {_fmt_time(snap.t_s)}  picked {snap.picked}/{total_items}: "
                f"{name:<32} dist={snap.distance_m:7.1f} m"
            )
        elif snap.event == "basket_ready":
            print(
                f"[{label:<11}] {_fmt_time(snap.t_s)}  BASKET READY  "
                f"time-to-prepare={_fmt_time(snap.t_s)}  distance={snap.distance_m:.1f} m"
            )
        elif bucket != state["bucket"]:
            state["bucket"] = bucket
            print(
                f"[{label:<11}] {_fmt_time(snap.t_s)}  live KPIs: picked {snap.picked}/{total_items}  "
                f"distance={snap.distance_m:7.1f} m"
            )

    return on_snapshot


def _print_trace(run) -> None:
    print(f"\nStep trace — {run.label} route")
    for ev in run.events:
        if ev.event == "start":
            print(f"  {_fmt_time(ev.t_s)}  start at entrance {ev.cell}")
        elif ev.event == "pick":
            print(f"  {_fmt_time(ev.t_s)}  pick {ev.product_id}  dist={ev.distance_m:.1f} m")
        elif ev.event == "basket_ready":
            print(f"  {_fmt_time(ev.t_s)}  basket ready  dist={ev.distance_m:.1f} m")


def _print_report(cmp: Comparison, store, total_items: int) -> None:
    b, o = cmp.baseline, cmp.optimized
    print()
    print(f"Store: {store.name}  ({store.width}x{store.height} cells, {store.cell_size_m} m/cell)")
    print(f"Items: {total_items}")
    print()
    print(f"{'KPI':<26}{'list-order':>14}{'optimized':>14}{'saving':>10}")
    print(
        f"{'time-to-prepare-basket':<26}{_fmt_time(b.time_to_prepare_s):>14}"
        f"{_fmt_time(o.time_to_prepare_s):>14}{cmp.time_saving_pct:>9.1f}%"
    )
    print(
        f"{'  of which walking':<26}{_fmt_time(b.walk_time_s):>14}"
        f"{_fmt_time(o.walk_time_s):>14}"
    )
    print(
        f"{'distance-covered (m)':<26}{b.distance_m:>14.1f}{o.distance_m:>14.1f}"
        f"{cmp.distance_saving_pct:>9.1f}%"
    )
    print()
    verdict = "MET" if cmp.meets_target else "NOT MET"
    print(
        f"Target: >= {TARGET_TIME_SAVING_PCT:.0f}% time-to-prepare saving -> "
        f"{cmp.time_saving_pct:.1f}% ({verdict})"
    )
    print(f"Optimiser time: {cmp.plan_time_s:.2f} s")


def cmd_generate(args) -> int:
    data = make_and_write(
        args.out,
        width_m=args.width_m,
        height_m=args.height_m,
        cell_size_m=args.cell_m,
        seed=args.seed,
    )
    print(f"Wrote {args.out}: {len(data['grid'][0])}x{len(data['grid'])} cells, "
          f"{len(data['products'])} products")
    return 0


def cmd_compare(args) -> int:
    store = load_store(args.map)
    if args.list == "-":
        text = sys.stdin.read()
    elif args.list:
        text = Path(args.list).read_text(encoding="utf-8")
    else:
        text = args.items
    items = parse_shopping_list(text)
    if not items:
        print("error: empty shopping list", file=sys.stderr)
        return 2
    product_ids = [pid for pid, _ in items]
    params = SimParams(
        walk_speed_mps=args.walk_speed, pick_time_s=args.pick_time, packing_time_s=args.pack_time
    )

    live = args.realtime is not None
    if live:
        print(f"Live simulation at {args.realtime:g}x real time\n")
        on_base = _live_printer("list-order", store, len(product_ids))
        on_opt = _live_printer("optimized", store, len(product_ids))
    else:
        on_base = on_opt = None

    try:
        cmp = compare_routes(
            store,
            product_ids,
            params=params,
            restarts=args.restarts,
            seed=args.seed,
            on_baseline_snapshot=on_base,
            on_optimized_snapshot=on_opt,
            speed=args.realtime,
        )
    except (ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.trace:
        _print_trace(cmp.baseline)
        _print_trace(cmp.optimized)
    _print_report(cmp, store, len(product_ids))
    if args.svg:
        render_svg(store, [cmp.baseline, cmp.optimized], args.svg)
        print(f"SVG written to {args.svg}")
    if args.json:
        out = {
            "store": store.name,
            "items": len(product_ids),
            "list_order": {
                "time_to_prepare_s": cmp.baseline.time_to_prepare_s,
                "distance_m": cmp.baseline.distance_m,
                "sequence": cmp.baseline.sequence,
            },
            "optimized": {
                "time_to_prepare_s": cmp.optimized.time_to_prepare_s,
                "distance_m": cmp.optimized.distance_m,
                "sequence": cmp.optimized.sequence,
            },
            "time_saving_pct": cmp.time_saving_pct,
            "distance_saving_pct": cmp.distance_saving_pct,
            "meets_target": cmp.meets_target,
        }
        Path(args.json).write_text(json.dumps(out, indent=2), encoding="utf-8")
        print(f"JSON written to {args.json}")
    return 0


def cmd_bench(args) -> int:
    store = load_store(args.map)
    pool = list(store.products)
    if args.items > len(pool):
        print("error: more items requested than products on the map", file=sys.stderr)
        return 2
    rng = random.Random(args.seed)
    params = SimParams(walk_speed_mps=args.walk_speed, pick_time_s=args.pick_time)
    savings: list[float] = []
    for trial in range(args.trials):
        ids = rng.sample(pool, args.items)
        cmp = compare_routes(store, ids, params=params, restarts=args.restarts, seed=trial)
        savings.append(cmp.time_saving_pct)
        print(
            f"trial {trial + 1:>3}: list-order {_fmt_time(cmp.baseline.time_to_prepare_s)}  "
            f"optimized {_fmt_time(cmp.optimized.time_to_prepare_s)}  "
            f"saving {cmp.time_saving_pct:5.1f}%  "
            f"distance saving {cmp.distance_saving_pct:5.1f}%"
        )
    mean = sum(savings) / len(savings)
    passed = sum(1 for s in savings if s >= TARGET_TIME_SAVING_PCT)
    print()
    print(f"time-to-prepare saving over {len(savings)} random lists of {args.items} items:")
    print(f"  mean {mean:.1f}%   min {min(savings):.1f}%   max {max(savings):.1f}%")
    print(f"  lists meeting the >= {TARGET_TIME_SAVING_PCT:.0f}% target: {passed}/{len(savings)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="route_optimizer", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="generate a synthetic large supermarket map")
    g.add_argument("--out", required=True)
    g.add_argument("--width-m", type=float, default=100.0)
    g.add_argument("--height-m", type=float, default=70.0)
    g.add_argument("--cell-m", type=float, default=0.5)
    g.add_argument("--seed", type=int, default=1)
    g.set_defaults(func=cmd_generate)

    def add_sim_args(p):
        p.add_argument("--walk-speed", type=float, default=1.2, help="m/s (default 1.2)")
        p.add_argument("--pick-time", type=float, default=8.0, help="s per item (default 8)")
        p.add_argument("--restarts", type=int, default=8)

    c = sub.add_parser("compare", help="optimise a shopping list and compare with list order")
    c.add_argument("--map", required=True)
    src = c.add_mutually_exclusive_group(required=True)
    src.add_argument("--list", help="file with id[:short name] entries, or '-' for stdin")
    src.add_argument("--items", help="inline comma-separated id[:short name] entries")
    c.add_argument("--pack-time", type=float, default=0.0)
    c.add_argument("--seed", type=int, default=0)
    c.add_argument("--realtime", type=float, metavar="SPEED",
                   help="pace the simulation at SPEED x real time and print live KPIs")
    c.add_argument("--trace", action="store_true", help="print every pick/event")
    c.add_argument("--svg", help="write an SVG of both routes")
    c.add_argument("--json", help="write KPIs as JSON")
    add_sim_args(c)
    c.set_defaults(func=cmd_compare)

    b = sub.add_parser("bench", help="repeat the comparison over random shopping lists")
    b.add_argument("--map", required=True)
    b.add_argument("--items", type=int, default=20)
    b.add_argument("--trials", type=int, default=30)
    b.add_argument("--seed", type=int, default=1)
    add_sim_args(b)
    b.set_defaults(func=cmd_bench)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
