"""Command line: python3 -m routeopt.cli <command> ...

Commands:
  solve MAP [--list LIST]     five summary lines: list order vs optimized order
  route MAP [--list LIST]     optimized order and its KPIs
  compare MAP [--list LIST]   list order and optimized KPIs as JSON
  simulate MAP [--list LIST] [--pace S]   one JSON line per step, KPIs running
  benchmark [--seed N]        seeded benchmark; prints PASS when saving is over 30%

Every refusal prints one line to stderr and exits 1.
"""
import argparse
import json
import sys
import time

from .model import RouteError, parse_list, parse_store
from .planner import Problem, best_order
from .simulate import iter_steps, run


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise RouteError(message)


def read_text(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        raise RouteError(f"{path}: file not found")
    except UnicodeDecodeError:
        raise RouteError(f"{path}: not a UTF-8 text file")
    except IsADirectoryError:
        raise RouteError(f"{path}: is a directory, not a file")
    except OSError as exc:
        raise RouteError(f"{path}: cannot be read ({exc.strerror or exc})")


def load(args):
    store = parse_store(read_text(args.map), args.map)
    list_text = read_text(args.list_file) if args.list_file else read_text(args.map)
    ids = parse_list(list_text, store, args.list_file or args.map)
    return Problem(store, ids)


def fmt(value):
    return f"{value:g}"


def cmd_solve(args, out):
    problem = load(args)
    order = best_order(problem)
    listed = list(range(1, problem.n + 1))
    _, base = run(problem, listed)
    _, opt = run(problem, order)
    saving = 0.0
    if base["time_to_prepare_basket"]:
        saving = 100.0 * (base["time_to_prepare_basket"] - opt["time_to_prepare_basket"]) \
            / base["time_to_prepare_basket"]
    out.write(f"list-order={','.join(base['order'])}\n")
    out.write(f"optimized-order={','.join(opt['order'])}\n")
    out.write(f"list-order distance={fmt(base['distance_covered'])} "
              f"time={fmt(base['time_to_prepare_basket'])}\n")
    out.write(f"optimized distance={fmt(opt['distance_covered'])} "
              f"time={fmt(opt['time_to_prepare_basket'])}\n")
    out.write(f"saving_pct={fmt(round(saving, 2))}\n")
    return 0


def cmd_route(args, out):
    problem = load(args)
    _, opt = run(problem, best_order(problem))
    out.write(f"order={','.join(opt['order'])}\n")
    out.write(f"distance={fmt(opt['distance_covered'])} time={fmt(opt['time_to_prepare_basket'])}\n")
    return 0


def cmd_compare(args, out):
    problem = load(args)
    _, base = run(problem, list(range(1, problem.n + 1)))
    _, opt = run(problem, best_order(problem))
    payload = {"list_order": base, "optimized": opt}
    out.write(json.dumps(payload, sort_keys=True) + "\n")
    return 0


def cmd_simulate(args, out):
    problem = load(args)
    order = best_order(problem)
    last_time = 0.0
    for record in iter_steps(problem, order):
        if args.pace:
            time.sleep((record["time_to_prepare_basket"] - last_time) * args.pace)
        last_time = record["time_to_prepare_basket"]
        out.write(json.dumps(record, sort_keys=True) + "\n")
        out.flush()
    return 0


def cmd_benchmark(args, out):
    from .generate import benchmark
    lines, passed, _ = benchmark(args.seed)
    for line in lines:
        out.write(line + "\n")
    return 0 if passed else 1


def build_parser():
    parser = _Parser(prog="routeopt")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("solve", "route", "compare", "simulate"):
        p = sub.add_parser(name)
        p.add_argument("map")
        p.add_argument("--list", dest="list_file", default=None)
        if name == "simulate":
            p.add_argument("--pace", type=float, default=0.0,
                           help="sleep this many real seconds per simulated second")
    b = sub.add_parser("benchmark")
    b.add_argument("--seed", type=int, default=7)
    return parser


COMMANDS = {
    "solve": cmd_solve,
    "route": cmd_route,
    "compare": cmd_compare,
    "simulate": cmd_simulate,
    "benchmark": cmd_benchmark,
}


def main(argv=None, out=None):
    out = out or sys.stdout
    try:
        args = build_parser().parse_args(argv)
        return COMMANDS[args.command](args, out)
    except RouteError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # never a traceback for the user
        print(f"error: cannot serve this input ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
