"""Command line: python3 -m busplanner NETWORK FROM TO TIME [--min-transfer MIN]."""

import argparse
import sys

from .network import BadInput, format_time, load_network, parse_time
from .planner import plan


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python3 -m busplanner",
        description="Earliest-arrival journey on a city bus network.",
    )
    parser.add_argument("network", help="network file")
    parser.add_argument("origin", help="start stop id or name")
    parser.add_argument("destination", help="destination stop id or name")
    parser.add_argument("depart", help="departure time, HH:MM or HH:MM:SS")
    parser.add_argument(
        "--min-transfer", type=int, default=3, metavar="MIN",
        help="minutes needed to change buses (default 3)",
    )
    args = parser.parse_args(argv)
    try:
        if args.min_transfer < 0:
            raise BadInput("--min-transfer must be 0 or more")
        departure = parse_time(args.depart)
        network = load_network(args.network)
        journey = plan(network, args.origin, args.destination, departure, args.min_transfer)
    except BadInput as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if journey is None:
        print(
            f"no journey possible from {args.origin} to {args.destination} departing {args.depart}",
            file=sys.stderr,
        )
        return 1
    print(f"arrive {format_time(journey.arrive)}")
    for number, leg in enumerate(journey.legs):
        if number:
            print(f"change at {leg.board_stop}")
        print(
            f"ride {leg.route} {leg.trip} {leg.board_stop} {format_time(leg.board_time)}"
            f" -> {leg.alight_stop} {format_time(leg.alight_time)}"
        )
    return 0
