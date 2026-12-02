"""Command line: optimize, simulate, benchmark. Refusals go to stderr with exit 2, no traceback."""

import argparse
import sys

from . import benchmark
from .simulate import compare, fmt, format_step, summary_lines
from .store import InputError, load_map, parse_items, read_list


def _common(parser):
    parser.add_argument("--speed", type=float, default=1.0, help="walking speed in cells per second")
    parser.add_argument("--pick-seconds", type=float, default=5.0, help="seconds per item picked")


def build_parser():
    parser = argparse.ArgumentParser(prog="routeopt", description="Supermarket picking-route optimizer.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("optimize", "simulate"):
        sp = sub.add_parser(name)
        sp.add_argument("--map", required=True, help="store map as JSON")
        source = sp.add_mutually_exclusive_group(required=True)
        source.add_argument("--list", dest="list_file", help="customer list file")
        source.add_argument("--items", help="customer list inline, e.g. 1:milk,2:eggs")
        _common(sp)
        if name == "simulate":
            sp.add_argument("--summary", action="store_true", help="print only the three summary lines")
    bp = sub.add_parser("benchmark", help="seeded benchmark: optimized vs list-order")
    bp.add_argument("--scenarios", type=int, default=40)
    bp.add_argument("--seed", type=int, default=1)
    _common(bp)
    return parser


def _check_numbers(args):
    if args.speed <= 0:
        raise InputError("--speed must be greater than 0")
    if args.pick_seconds < 0:
        raise InputError("--pick-seconds must not be negative")
    if args.command == "benchmark" and args.scenarios < 1:
        raise InputError("--scenarios must be at least 1")


def _load(args):
    store = load_map(args.map)
    text = read_list(args.list_file) if args.list_file is not None else args.items
    ids = parse_items(text, store)  # a refused list prints only its refusal
    for message in store.warnings:
        print(f"warning: {message}", file=sys.stderr)
    return store, ids


def cmd_optimize(args):
    store, ids = _load(args)
    result = compare(store, ids, args.speed, args.pick_seconds)
    for number, pid in enumerate(result.optimized.ids, start=1):
        product = store.products[pid]
        x, y = store.grid.xy(store.pick[pid])
        print(f"stop {number}: id={pid} name={product.name} cell={x},{y}")
    o = result.optimized
    print(f"distance={o.distance} time={fmt(o.time)}")
    return 0


def cmd_simulate(args):
    store, ids = _load(args)
    result = compare(store, ids, args.speed, args.pick_seconds)
    if not args.summary:
        for step in result.optimized.steps + result.listorder.steps:
            print(format_step(step))
    for line in summary_lines(result):
        print(line)
    return 0


def cmd_benchmark(args):
    results = benchmark.run(args.scenarios, args.seed, args.speed, args.pick_seconds)
    for r in results:
        print(f"scenario={r.name} items={r.items} optimized_time={fmt(r.optimized_time)} "
              f"list_time={fmt(r.listorder_time)} saving={r.saving:.1f}%")
    mean = benchmark.mean_saving(results)
    worst = min(r.saving for r in results)
    met = "yes" if mean > benchmark.TARGET_SAVING else "no"
    print(f"scenarios={len(results)} mean_saving={mean:.1f}% min_saving={worst:.1f}% "
          f"target={benchmark.TARGET_SAVING:.0f}% met={met}")
    return 0


HANDLERS = {"optimize": cmd_optimize, "simulate": cmd_simulate, "benchmark": cmd_benchmark}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        _check_numbers(args)
        return HANDLERS[args.command](args)
    except (InputError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
