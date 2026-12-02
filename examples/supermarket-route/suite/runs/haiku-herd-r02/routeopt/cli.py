"""Command line: python3 -m routeopt FILE [--list FILE] [--trace] [--delay SECONDS]"""

from __future__ import annotations

import argparse
import sys
import time

from .api import solve
from .model import RouteError


def _fail(message: str) -> int:
    print(f"routeopt: error: {message}", file=sys.stderr)
    return 1


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="routeopt",
        description="Best picking route through a supermarket, against the list-order route.",
    )
    parser.add_argument("file", help="store file with MAP, PRODUCTS and LIST sections")
    parser.add_argument("--list", dest="list_file", help="customer list file (replaces LIST)")
    parser.add_argument("--trace", action="store_true", help="print one line per step, both routes")
    parser.add_argument("--delay", type=float, default=0.0,
                        help="seconds to wait after each trace line (live view)")
    args = parser.parse_args(argv)
    try:
        text = _read(args.file)
        list_text = _read(args.list_file) if args.list_file else None
        solution = solve(text, list_text)
    except RouteError as err:
        return _fail(str(err))
    except UnicodeDecodeError:
        return _fail(f"{args.file} is not a UTF-8 text file")
    except OSError as err:
        return _fail(f"cannot read {err.filename}: {err.strerror}")

    if args.trace:
        for label, run in (("optimized", solution.optimized), ("baseline", solution.baseline)):
            print(f"{label} route:")
            for step in run.steps:
                print(step.line(), flush=True)
                if args.delay:
                    time.sleep(args.delay)
    opt, base = solution.optimized, solution.baseline
    print(f"order: {' '.join(solution.order)}")
    print(f"optimized: distance={opt.distance} time={opt.time}")
    print(f"baseline: distance={base.distance} time={base.time}")
    print(f"saving: time={solution.time_saving:.1f}% distance={solution.distance_saving:.1f}%")
    return 0
