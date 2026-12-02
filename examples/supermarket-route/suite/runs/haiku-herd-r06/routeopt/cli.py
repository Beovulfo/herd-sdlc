"""Command line: python3 -m routeopt STORE [--list FILE] [--trace]"""
import argparse
import sys

from .planner import plan
from .store import RouteError, parse_list, parse_store, read_list_file


def _load(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _trace_lines(route, store, width):
    lines = []
    moved = 0
    for index, (kind, cell, pid) in enumerate(route.steps, start=1):
        r, c = divmod(cell, width)
        if kind == "move":
            moved += 1
            what = f"move to ({r},{c})"
        else:
            what = f"pick {pid}:{store.products[pid].name} at ({r},{c})"
        lines.append(f"[{route.name}] step {index} {what} time={index} distance={moved}")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="routeopt",
        description="Best picking route for one customer's basket in a supermarket map.",
    )
    parser.add_argument("store", help="store file with MAP and PRODUCTS (and LIST unless --list is given)")
    parser.add_argument("--list", dest="list_file", help="file with the requested products, one id:short name per line")
    parser.add_argument("--trace", action="store_true", help="print every step with running time and distance")
    args = parser.parse_args(argv)
    try:
        store, list_lines = parse_store(_load(args.store))
        if args.list_file:
            if list_lines is not None:
                raise RouteError("the list is given twice: in STORE and with --list")
            list_lines = read_list_file(_load(args.list_file))
        if list_lines is None:
            raise RouteError("no LIST section and no --list file")
        entries = parse_list(list_lines, store)
        result = plan(store, entries)
    except RouteError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: cannot read {error.filename}: {error.strerror}", file=sys.stderr)
        return 1
    except UnicodeDecodeError:
        print("error: input file is not UTF-8 text", file=sys.stderr)
        return 1

    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    lo, oo = result.list_route, result.opt_route
    if args.trace:
        for route in (lo, oo):
            for line in _trace_lines(route, store, result.width):
                print(line)
    print(f"list-order: distance={lo.distance} time={lo.time}")
    print(f"optimized: distance={oo.distance} time={oo.time}")
    print(f"time-saving: {100.0 * (lo.time - oo.time) / lo.time:.1f}%")
    return 0
