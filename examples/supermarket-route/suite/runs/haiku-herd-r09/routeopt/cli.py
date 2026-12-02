"""Command line: summary, simulate, benchmark."""

import argparse
import sys

from .mapio import InputError, load_requested, load_store
from .sim import PICK_TIME_S, SPEED_MPS, compare, format_event, saving_fraction, simulate


def _common(p):
    p.add_argument("map", help="map file")
    p.add_argument("--list", dest="list_path", help="customer list file (default: the map's [list] section)")
    p.add_argument("--speed", type=float, default=SPEED_MPS, help="walking speed, m/s (default 1.0)")
    p.add_argument("--pick-time", type=float, default=PICK_TIME_S, help="seconds per pick (default 5.0)")


def build_parser():
    parser = argparse.ArgumentParser(prog="routeopt", description="Supermarket picking route optimizer")
    sub = parser.add_subparsers(dest="command", required=True)

    s = sub.add_parser("summary", help="list-order vs optimized KPIs and the saving")
    _common(s)

    m = sub.add_parser("simulate", help="step-by-step simulation, one line per event")
    _common(m)
    m.add_argument("--route", choices=("list", "optimized"), default="optimized")

    b = sub.add_parser("benchmark", help="run the fixed scenario set and report the saving")
    b.add_argument("--check", action="store_true", help="exit 1 unless every mean saving is above 30%%")
    return parser


def cmd_summary(args):
    store = load_store(args.map)
    products = load_requested(store, args.map, args.list_path)
    _, _, _, kl, ko = compare(store, products, args.speed, args.pick_time)
    print(f"list-order: distance={kl.distance_m:.1f} m time={kl.time_s:.1f} s")
    print(f"optimized: distance={ko.distance_m:.1f} m time={ko.time_s:.1f} s")
    print(f"saving: {saving_fraction(kl, ko) * 100:.1f}%")
    return 0


def cmd_simulate(args):
    store = load_store(args.map)
    products = load_requested(store, args.map, args.list_path)
    planner, listed, optimized, _, _ = compare(store, products, args.speed, args.pick_time)
    stops = listed if args.route == "list" else optimized
    for ev in simulate(planner, stops, args.speed, args.pick_time):
        print(format_event(ev), flush=True)
    return 0


def cmd_benchmark(args):
    from .bench import run_benchmark

    result = run_benchmark()
    for family, mean in result["family_means"].items():
        print(f"family={family} scenarios={result['family_counts'][family]} mean_saving={mean * 100:.1f}%")
    print(f"overall scenarios={result['count']} mean_saving={result['overall'] * 100:.1f}%")
    if args.check:
        failing = [f for f, m in result["family_means"].items() if m <= 0.30]
        if result["overall"] <= 0.30 or failing:
            print(f"check failed: mean saving must be above 30% overall and per family", file=sys.stderr)
            return 1
        print("check passed: mean saving above 30% overall and in every family")
    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "summary":
            return cmd_summary(args)
        if args.command == "simulate":
            return cmd_simulate(args)
        return cmd_benchmark(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: {exc.strerror or exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # never show a traceback to the user
        print(f"error: internal failure: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3
