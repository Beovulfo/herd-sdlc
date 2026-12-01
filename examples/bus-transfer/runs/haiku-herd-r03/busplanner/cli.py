"""Command line: python3 -m busplanner NETWORK.json FROM TO TIME [--json] [--min-transfer MIN]

Exit codes: 0 journey found, 2 no journey possible, 1 bad input or query.
"""

import argparse
import json
import sys

from .planner import DEFAULT_MIN_TRANSFER, plan
from .timetable import format_time

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_JOURNEY = 2


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # bad arguments exit 1, like bad data
        self.exit(EXIT_ERROR, f"error: {message}\n")


def _build_parser():
    parser = _Parser(
        prog="busplanner",
        description="Earliest-arrival bus journey from FROM to TO departing at TIME.",
    )
    parser.add_argument("network", help="JSON file with stops, routes and timetables")
    parser.add_argument("origin", metavar="FROM", help="start stop id or unique name")
    parser.add_argument("destination", metavar="TO", help="destination stop id or unique name")
    parser.add_argument("time", metavar="TIME", help="departure time, HH:MM or HH:MM:SS")
    parser.add_argument("--json", action="store_true", help="print the journey as JSON")
    parser.add_argument(
        "--min-transfer", type=float, default=DEFAULT_MIN_TRANSFER / 60, metavar="MIN",
        help="minimum minutes between buses (default 3)",
    )
    return parser


def _load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except OSError as error:
        raise ValueError(f"cannot read {path}: {error.strerror or error}") from None
    except UnicodeDecodeError:
        raise ValueError(f"{path} is not UTF-8 text") from None
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not valid JSON (line {error.lineno}: {error.msg})") from None


def _print_text(journey):
    if not journey.found:
        print("no journey")
        print(f"reason: {journey.explanation}")
        return
    if not journey.legs:
        print(f"arrive {journey.destination} {format_time(journey.arrival)}")
        return
    for number, leg in enumerate(journey.legs):
        if number:
            print(f"change at {leg.board}")
        print(
            f"{leg.route}/{leg.trip} {leg.board} {format_time(leg.board_time)} -> "
            f"{leg.alight} {format_time(leg.alight_time)}"
        )
    print(f"arrive {journey.destination} {format_time(journey.arrival)}")


def _print_json(journey):
    print(json.dumps({
        "found": journey.found,
        "origin": journey.origin,
        "destination": journey.destination,
        "depart": format_time(journey.depart),
        "arrival": format_time(journey.arrival) if journey.found else None,
        "reason": journey.reason,
        "explanation": journey.explanation,
        "changes": journey.changes,
        "legs": [
            {
                "route": leg.route,
                "trip": leg.trip,
                "board": leg.board,
                "board_time": format_time(leg.board_time),
                "alight": leg.alight,
                "alight_time": format_time(leg.alight_time),
            }
            for leg in journey.legs
        ],
    }, indent=2))


def main(argv=None):
    args = _build_parser().parse_args(argv)
    try:
        if args.min_transfer < 0:
            raise ValueError("--min-transfer must be 0 or more minutes")
        network = _load(args.network)
        journey = plan(
            network, args.origin, args.destination, args.time,
            min_transfer=round(args.min_transfer * 60),
        )
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_ERROR
    if args.json:
        _print_json(journey)
    else:
        _print_text(journey)
    return EXIT_OK if journey.found else EXIT_NO_JOURNEY
