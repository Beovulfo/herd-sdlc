"""Command line.

python3 -m busplan FEED.json --from S --to D --depart HH:MM [--min-change MIN] [--json]

Exit codes: 0 journey printed, 1 no journey possible, 2 bad input.
"""

import argparse
import json
import math
import sys

from .feed import FeedError, QueryError, format_time, load_feed, parse_time
from .planner import plan


def _depart(text):
    try:
        return parse_time(text)
    except ValueError as exc:
        raise QueryError(str(exc)) from None


def _min_change(text):
    try:
        minutes = float(text)
    except ValueError:
        raise QueryError(f"bad --min-change {text!r}: give minutes, 0 or more") from None
    if not math.isfinite(minutes) or minutes < 0:
        raise QueryError(f"bad --min-change {text!r}: give minutes, 0 or more")
    return round(minutes * 60)


def _text(journey):
    lines = [f"Arrive {journey.dest} {format_time(journey.arrival)}"]
    for k, leg in enumerate(journey.legs):
        if k:
            lines.append(f"Change at {leg.board}")
        lines.append(f"Leg {k + 1}: {leg.route} {leg.board} {format_time(leg.depart)} "
                     f"-> {leg.alight} {format_time(leg.arrive)}")
    return "\n".join(lines)


def _json(journey):
    return json.dumps({
        "arrival": format_time(journey.arrival),
        "legs": [{"route": leg.route, "trip": leg.trip, "from": leg.board, "to": leg.alight,
                  "depart": format_time(leg.depart), "arrive": format_time(leg.arrive)}
                 for leg in journey.legs],
        "changes": list(journey.changes),
    }, indent=2)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="busplan",
                                     description="Earliest-arrival journey on a bus feed.")
    parser.add_argument("feed", help="feed JSON file: stops, routes and trips")
    parser.add_argument("--from", dest="start", required=True, help="start stop id or name")
    parser.add_argument("--to", dest="dest", required=True, help="destination stop id or name")
    parser.add_argument("--depart", required=True, help="departure time, HH:MM or HH:MM:SS")
    parser.add_argument("--min-change", default="3", metavar="MIN",
                        help="minutes needed to change buses (default 3)")
    parser.add_argument("--json", action="store_true", help="print the journey as JSON")
    args = parser.parse_args(argv)

    try:
        feed = load_feed(args.feed)
        start = feed.resolve(args.start)
        dest = feed.resolve(args.dest)
        depart = _depart(args.depart)
        min_change = _min_change(args.min_change)
    except (FeedError, QueryError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    journey = plan(feed, start, dest, depart, min_change)
    if journey is None:
        print(f"no journey possible: no bus gets from {start} to {dest} after "
              f"{args.depart} with {min_change / 60:g} min to change", file=sys.stderr)
        return 1
    print(_json(journey) if args.json else _text(journey))
    return 0
