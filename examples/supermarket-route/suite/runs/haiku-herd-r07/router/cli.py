"""Command line: python3 -m router --map MAP [--list LIST] [--summary]

Output (per route, optimized then baseline, without --summary)::

    ROUTE optimized
    STEP 1 kind=move pos=1,1 distance=1 time=1
    STEP 2 kind=pick pos=1,2 id=1 distance=2 time=7
    ...
    KPI route=optimized time_to_prepare=23 distance=8
    KPI route=baseline time_to_prepare=25 distance=10
    SAVING time=8.0%
    SAVING distance=20.0%

Exit codes: 0 served, 2 input refused (one message on stderr), 3 unexpected failure.
"""
import argparse
import sys

from .plan import plan_routes
from .simulate import simulate
from .store import InputError, load_store


def _saving(base, opt):
    if base <= 0:
        return 0.0
    return (base - opt) * 100.0 / base


def _kpis(route):
    """(time_to_prepare, distance) of a route, from the simulated steps."""
    last = None
    for last in simulate(route.units()):
        pass
    if last is None:
        return 0, 0
    return last.time, last.distance


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m router", description=__doc__.split("\n")[0])
    parser.add_argument("--map", required=True, help="supermarket map file")
    parser.add_argument("--list", default=None, help="customer list file (default: LIST block in the map)")
    parser.add_argument("--summary", action="store_true", help="print only KPI and SAVING lines")
    args = parser.parse_args(argv)
    try:
        store = load_store(args.map, args.list)
        for note in store.warnings:
            print("warning: %s" % note, file=sys.stderr)
        optimized, baseline = plan_routes(store)
        if not args.summary:
            for route in (optimized, baseline):
                print("ROUTE %s" % route.name)
                for step in simulate(route.units()):
                    print("STEP %d kind=%s pos=%d,%d%s distance=%d time=%d" % (
                        step.index,
                        step.kind,
                        *store.rc(step.cell),
                        "" if step.product_id is None else " id=%s" % step.product_id,
                        step.distance,
                        step.time,
                    ))
        kpis = {}
        for route in (optimized, baseline):
            kpis[route.name] = _kpis(route)
            time, distance = kpis[route.name]
            print("KPI route=%s time_to_prepare=%d distance=%d" % (route.name, time, distance))
        opt_time, opt_dist = kpis["optimized"]
        base_time, base_dist = kpis["baseline"]
        print("SAVING time=%.1f%%" % _saving(base_time, opt_time))
        print("SAVING distance=%.1f%%" % _saving(base_dist, opt_dist))
        return 0
    except InputError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    except Exception as exc:  # never show a traceback to the user
        print("error: unexpected failure (%s)" % exc.__class__.__name__, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
