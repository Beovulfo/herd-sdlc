"""Command line: python3 -m routeopt MAP LIST [--summary] [--step-seconds S] [--pick-seconds S]."""

from __future__ import annotations

import argparse
import json
import sys

from .api import LIST_ROUTE, OPTIMIZED_ROUTE, prepare, route_events, summary_lines, route_totals
from .store import RouteError, read_text


def _non_negative(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}")
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more: {text!r}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="routeopt",
        description="Find the shortest picking route for a shopping list and simulate it step by step.",
    )
    parser.add_argument("map", help="supermarket map file (grid, '---', product lines)")
    parser.add_argument("list", help="shopping list file (one id:short name per line)")
    parser.add_argument("--summary", action="store_true",
                        help="print only the three summary lines, not the step events")
    parser.add_argument("--step-seconds", type=_non_negative, default=1.0,
                        help="seconds per one-cell move (default 1)")
    parser.add_argument("--pick-seconds", type=_non_negative, default=5.0,
                        help="seconds per pick (default 5)")
    return parser


def run(args) -> int:
    map_text = read_text(args.map)
    list_text = read_text(args.list)
    plan = prepare(map_text, list_text, args.map, args.list)
    if not args.summary:
        for which in (LIST_ROUTE, OPTIMIZED_ROUTE):
            for event in route_events(plan, which, args.step_seconds, args.pick_seconds):
                print(json.dumps(event), flush=True)
    list_end = route_totals(plan, LIST_ROUTE, args.step_seconds, args.pick_seconds)
    opt_end = route_totals(plan, OPTIMIZED_ROUTE, args.step_seconds, args.pick_seconds)
    for line in summary_lines(list_end, opt_end):
        print(line, flush=True)
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except RouteError as exc:
        print(f"routeopt: error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # no traceback for the user, whatever went wrong
        print(f"routeopt: error: unexpected failure ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 3
