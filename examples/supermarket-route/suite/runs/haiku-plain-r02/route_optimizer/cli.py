"""Command-line interface.

    python -m route_optimizer generate --width 200 --height 140 --out maps/big.json
    python -m route_optimizer run --map maps/big.json --basket baskets/order.txt
    python -m route_optimizer run --map maps/big.json --random 30 --realtime 20
    python -m route_optimizer bench --sizes small,medium,large --basket-sizes 10,20,40
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time

from .generator import generate_store, random_basket
from .planner import Planner
from .report import format_summary, write_svg
from .simulator import Event, compare
from .store import Store, load_basket

SIZES = {
    "small": (40, 30),
    "medium": (100, 70),
    "large": (200, 140),
    "hypermarket": (300, 200),
}


class LivePrinter:
    """Prints KPIs while the delivery guy walks (throttled to ~10 updates/s)."""

    def __init__(self, store: Store, realtime: bool):
        self.store = store
        self.realtime = realtime
        self.last = 0.0

    def __call__(self, label: str, ev: Event) -> None:
        if ev.kind == "step":
            if not self.realtime or time.monotonic() - self.last < 0.1:
                return
            self.last = time.monotonic()
            print(
                f"\r[{label:<10}] t={ev.time_s:7.1f}s  distance={ev.distance_m:7.1f}m  picked={ev.picked:<3}",
                end="",
                flush=True,
            )
        elif ev.kind in ("pick", "done"):
            clear = f"\r{' ' * 72}\r" if self.realtime else ""
            if ev.kind == "pick":
                text = f"picked {ev.label:<22} ({ev.picked} items)  distance={ev.distance_m:.1f}m"
            else:
                text = f"DONE  time-to-prepare={ev.time_s:.1f}s  distance={ev.distance_m:.1f}m"
            print(f"{clear}[{label:<10}] t={ev.time_s:7.1f}s  {text}")


def cmd_generate(args) -> int:
    data = generate_store(args.width, args.height, seed=args.seed, shelf_len=args.shelf_len,
                          island_density=args.islands, cell_size_m=args.cell_size)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    print(f"wrote {args.out}: {args.width}x{args.height} cells, {len(data['products'])} products")
    return 0


def cmd_run(args) -> int:
    store = Store.load(args.map)
    if args.basket:
        items = load_basket(store, args.basket)
    else:
        items = random_basket(store, args.random, random.Random(args.seed))
    if not items:
        print("basket is empty", file=sys.stderr)
        return 1

    print(f"store: {store.name} ({store.width}x{store.height} cells, {store.cell_size_m} m/cell)")
    print(f"basket: {len(items)} items")
    t0 = time.perf_counter()
    planner = Planner(store, items)
    planner.optimal_order()
    print(f"planning took {time.perf_counter() - t0:.2f} s")

    printer = LivePrinter(store, realtime=args.realtime > 0)
    result = compare(
        store, items,
        walk_speed_mps=args.walk_speed, pick_time_s=args.pick_time,
        on_event=printer, speed_factor=args.realtime, planner=planner,
    )
    print()
    print(format_summary(result))
    met = result["time_saving_pct"] >= 30.0
    print(f"\ntime-to-prepare saving: {result['time_saving_pct']:.1f} %  (target >= 30 %: {'MET' if met else 'NOT MET'})")

    if args.svg:
        write_svg(store, [("list-order", "#d93025", result["baseline"]),
                          ("optimized", "#188038", result["optimized"])], args.svg)
        print(f"wrote {args.svg}")
    if args.json:
        out = {
            "store": store.name,
            "basket_size": len(items),
            "assumptions": {"walk_speed_mps": args.walk_speed, "pick_time_s": args.pick_time,
                            "cell_size_m": store.cell_size_m},
            "list_order": {"sequence": [p.id for p in items],
                           "time_to_prepare_s": result["baseline"].time_to_prepare_s,
                           "distance_m": result["baseline"].distance_m},
            "optimized": {"sequence": result["optimized"].sequence,
                          "time_to_prepare_s": result["optimized"].time_to_prepare_s,
                          "distance_m": result["optimized"].distance_m},
            "time_saving_pct": result["time_saving_pct"],
            "distance_saving_pct": result["distance_saving_pct"],
        }
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
        print(f"wrote {args.json}")
    return 0


def cmd_bench(args) -> int:
    """Monte-Carlo benchmark: random customer lists (random order) vs the optimizer."""
    sizes = [s.strip() for s in args.sizes.split(",") if s.strip()]
    basket_sizes = [int(b) for b in args.basket_sizes.split(",")]
    print(f"{'store':<12}{'cells':>8}{'basket':>8}{'trials':>8}{'median time-saving':>20}"
          f"{'min':>8}{'max':>8}{'>=30%':>8}{'plan ms':>10}")
    for name in sizes:
        width, height = SIZES[name]
        store = Store.from_dict(generate_store(width, height, seed=args.seed))
        rng = random.Random(args.seed)
        for k in basket_sizes:
            savings, plan_ms = [], []
            for _ in range(args.trials):
                items = random_basket(store, k, rng)
                t0 = time.perf_counter()
                planner = Planner(store, items)
                planner.optimal_order()
                plan_ms.append((time.perf_counter() - t0) * 1000)
                res = compare(store, items, walk_speed_mps=args.walk_speed, pick_time_s=args.pick_time,
                              planner=planner)
                savings.append(res["time_saving_pct"])
            hit = sum(s >= 30.0 for s in savings) / len(savings) * 100
            print(f"{name:<12}{store.size:>8}{k:>8}{args.trials:>8}{statistics.median(savings):>19.1f}%"
                  f"{min(savings):>7.1f}%{max(savings):>7.1f}%{hit:>7.0f}%{statistics.median(plan_ms):>10.1f}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="route_optimizer", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="generate a synthetic store map")
    g.add_argument("--width", type=int, default=120)
    g.add_argument("--height", type=int, default=80)
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--shelf-len", type=int, default=12)
    g.add_argument("--islands", type=float, default=0.02)
    g.add_argument("--cell-size", type=float, default=0.5)
    g.add_argument("--out", required=True)
    g.set_defaults(func=cmd_generate)

    r = sub.add_parser("run", help="simulate list-order vs optimized route")
    r.add_argument("--map", required=True)
    src = r.add_mutually_exclusive_group(required=True)
    src.add_argument("--basket", help="file with one 'id:short name' per line (list order)")
    src.add_argument("--random", type=int, help="use a random basket of N products")
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--walk-speed", type=float, default=1.2, help="m/s")
    r.add_argument("--pick-time", type=float, default=6.0, help="seconds per item")
    r.add_argument("--realtime", type=float, default=0.0,
                   help="playback speed factor (1 = real time, 20 = 20x); 0 = instant")
    r.add_argument("--svg", help="write a route picture")
    r.add_argument("--json", help="write KPIs as JSON")
    r.set_defaults(func=cmd_run)

    b = sub.add_parser("bench", help="benchmark savings over random baskets")
    b.add_argument("--sizes", default="small,medium,large")
    b.add_argument("--basket-sizes", default="10,20,40")
    b.add_argument("--trials", type=int, default=20)
    b.add_argument("--seed", type=int, default=7)
    b.add_argument("--walk-speed", type=float, default=1.2)
    b.add_argument("--pick-time", type=float, default=6.0)
    b.set_defaults(func=cmd_bench)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
