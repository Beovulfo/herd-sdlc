"""Command line: python3 -m routeopt simulate|summary --map M --list L | benchmark"""
import argparse
import sys

from .sim import simulate
from .store import RouteError


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="routeopt")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("simulate", "summary"):
        sp = sub.add_parser(name)
        sp.add_argument("--map", required=True)
        sp.add_argument("--list", required=True)
    sub.add_parser("benchmark")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "benchmark":
            from .bench import run_benchmark
            return run_benchmark()
        steps, summary = simulate(_read(args.map), _read(args.list))
        if args.cmd == "simulate":
            for line in steps:
                print(line)
        for line in summary:
            print(line)
        return 0
    except RouteError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # any other failure is still a clean message
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
