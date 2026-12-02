"""Command line: python3 -m supermarket.cli SCENARIO [--list FILE] [options]

Output (stdout):
  ROUTE <strategy>: id:short name id:short name ...
  step N move r,c distance=D time=T          (grid; graph: move NODE)
  step N pick id:short name at r,c distance=D time=T
  KPI strategy=<strategy> time-to-prepare-basket=T distance-covered=D

--compare prints the optimized and list-order KPI lines and the SAVING line.
Refusals print one line to stderr, start with "error:" and exit 1.
"""

import argparse
import math
import sys
import time as clock

from . import api
from .scenario import ScenarioError


def _fmt(value):
    return "%.10g" % value


def _positive(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("must be a positive number")
    return value


def _non_negative(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("must be a number, not negative")
    return value


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _kpi(result):
    return (
        f"KPI strategy={result.strategy} time-to-prepare-basket={_fmt(result.time)} "
        f"distance-covered={_fmt(result.distance)}"
    )


def _saving_line(optimized, listed):
    return (
        f"SAVING time={api.saving(listed.time, optimized.time):.1f}% "
        f"distance={api.saving(listed.distance, optimized.distance):.1f}%"
    )


def _step_line(number, event):
    if event.kind == "move":
        head = f"move {event.where}"
    else:
        product = event.product
        head = f"pick {product.pid}:{product.name} at {event.where}"
    return f"step {number} {head} distance={_fmt(event.distance)} time={_fmt(event.time)}"


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python3 -m supermarket.cli",
        description="Plan and simulate the picker route through a supermarket.",
    )
    parser.add_argument("scenario", help="scenario file: GRID or EDGES map, PRODUCTS, LIST")
    parser.add_argument("--list", dest="list_file", help="customer list file; replaces the LIST section")
    parser.add_argument("--strategy", choices=api.STRATEGIES, default="optimized",
                        help="route to simulate (default: optimized)")
    parser.add_argument("--compare", action="store_true",
                        help="print the optimized and list-order KPIs and the saving")
    parser.add_argument("--walk-speed", type=_positive, default=1.0,
                        help="cells (or edge weight units) per second (default: 1)")
    parser.add_argument("--pick-seconds", type=_non_negative, default=5.0,
                        help="seconds per pick (default: 5)")
    parser.add_argument("--delay", type=_non_negative, default=0.0,
                        help="seconds to wait after each printed step, for a live view (default: 0)")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        text = _read(args.scenario)
        list_text = _read(args.list_file) if args.list_file else None
        loaded = api.load(text, list_text)
        if args.compare:
            optimized, listed = (
                api.run(loaded, "optimized", args.walk_speed, args.pick_seconds),
                api.run(loaded, "list-order", args.walk_speed, args.pick_seconds),
            )
            print(_kpi(optimized))
            print(_kpi(listed))
            print(_saving_line(optimized, listed))
            return 0
        result = api.run(loaded, args.strategy, args.walk_speed, args.pick_seconds)
    except ScenarioError as exc:
        return _fail(str(exc))
    except OSError as exc:
        return _fail(f"cannot read {exc.filename}: {exc.strerror}")
    except Exception as exc:  # one clear line instead of a traceback
        return _fail(f"{type(exc).__name__}: {exc}")

    print("ROUTE {}: {}".format(result.strategy, " ".join(
        f"{stop.product.pid}:{stop.product.name}" for stop in result.order)))
    for number, event in enumerate(result.events, 1):
        print(_step_line(number, event), flush=True)
        if args.delay:
            clock.sleep(args.delay)
    print(_kpi(result))
    return 0


def _fail(message):
    print(f"error: {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
