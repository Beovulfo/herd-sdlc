"""Command line: compare the optimized route with list order, or simulate one route step by step.

  python3 -m routeopt compare  --map MAP.json --list LIST.txt [--min-saving N]
  python3 -m routeopt simulate --map MAP.json --list LIST.txt [--strategy optimized|list-order] [--delay S]
"""
import argparse
import sys
import time

from routeopt.model import RouteError, load_list, load_map
from routeopt.plan import build_plan
from routeopt.trace import strategies


def merged_requests(list_entries):
    """Merge repeated ids in list order. Ids that repeat with a different name are kept as given;
    the planner refuses a name that differs from the map."""
    seen = {}
    for pid, name in list_entries:
        if pid not in seen:
            seen[pid] = name
        elif name is not None and seen[pid] is not None and name.casefold() != seen[pid].casefold():
            raise RouteError(f"product {pid} is listed with two different names: '{seen[pid]}' and '{name}'")
        elif seen[pid] is None:
            seen[pid] = name
    return list(seen.items())


def _load(args):
    map_data = load_map(args.map)
    requested = merged_requests(load_list(args.list))
    return build_plan(map_data, requested)


def cmd_compare(args):
    plan = _load(args)
    runs = strategies(plan, args.step_seconds, args.pick_seconds)
    last = {name: steps[-1] for name, steps in runs.items()}
    opt, lst = last["optimized"], last["list-order"]
    saving = (lst.time - opt.time) / lst.time * 100
    print(f"optimized distance={opt.distance} time={opt.time}")
    print(f"list-order distance={lst.distance} time={lst.time}")
    print(f"saving={saving:.1f}%")
    if args.min_saving is not None and not saving > args.min_saving:
        print(f"error: saving {saving:.1f}% is not more than {args.min_saving:g}%", file=sys.stderr)
        return 1
    return 0


def cmd_simulate(args):
    plan = _load(args)
    steps = strategies(plan, args.step_seconds, args.pick_seconds)[args.strategy]
    for step in steps:
        if step.kind == "move":
            text = f"step {step.n}: move to ({step.cell[0]},{step.cell[1]})"
        else:
            text = (f"step {step.n}: pick {step.product.id} {step.product.name} "
                    f"at ({step.cell[0]},{step.cell[1]})")
        print(f"{text} time={step.time} distance={step.distance}", flush=True)
        if args.delay:
            time.sleep(args.delay)
    last = steps[-1]
    print(f"KPI time_to_prepare_basket={last.time} distance_covered={last.distance}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="routeopt", description="Picking-route optimizer for supermarket maps.")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--map", required=True, help="map JSON: grid, start, products")
        p.add_argument("--list", required=True, help="shopping list: id:short name, per line or comma separated")
        p.add_argument("--step-seconds", type=int, default=1, help="seconds per move (default 1)")
        p.add_argument("--pick-seconds", type=int, default=5, help="seconds per pick (default 5)")

    compare = sub.add_parser("compare", help="optimized route against list order")
    common(compare)
    compare.add_argument("--min-saving", type=float, default=None,
                         help="exit 1 unless the saving is more than this many percent")
    compare.set_defaults(func=cmd_compare)

    simulate = sub.add_parser("simulate", help="print the route step by step with running KPIs")
    common(simulate)
    simulate.add_argument("--strategy", choices=["optimized", "list-order"], default="optimized")
    simulate.add_argument("--delay", type=float, default=0.0, help="seconds to wait after each step")
    simulate.set_defaults(func=cmd_simulate)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except RouteError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
