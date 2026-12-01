"""Command-line journey planner.

Example:
    python -m busplanner examples/sample-feed \\
        --from "Central Station" --to "Airport" --depart "2026-12-01 08:30"
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date

from .gtfs import FeedError, format_time, load_feed, parse_clock
from .planner import Journey, Ride, explain_no_journey, plan


def resolve_stops(tt, query: str) -> list:
    """Stop numbers for a stop id or name.

    An exact stop_id wins.  Otherwise every stop whose name matches exactly
    (case-insensitively) is used, since a city often has several stops with
    the same name.  Failing that, suggestions are given.
    """
    if query in tt.stop_index:
        return [tt.stop_index[query]]
    q = query.casefold().strip()
    exact = [i for i, name in enumerate(tt.stop_names) if name.casefold() == q]
    if exact:
        return exact
    similar = [name for name in tt.stop_names if q and q in name.casefold()]
    hint = ""
    if similar:
        hint = "  Did you mean: " + "; ".join(sorted(set(similar))[:8]) + "?"
    raise LookupError(f"no stop matches {query!r}.{hint}")


def parse_depart(text: str, default_day: date) -> tuple:
    """'YYYY-MM-DD HH:MM[:SS]' or 'HH:MM[:SS]' (today) -> (service day, seconds)."""
    text = text.strip()
    if " " in text:
        day_part, clock = text.split(None, 1)
        day = date.fromisoformat(day_part)
    else:
        day, clock = default_day, text
    return day, parse_clock(clock)


def _leg_dict(tt, leg) -> dict:
    if isinstance(leg, Ride):
        return {
            "type": "bus",
            "trip_id": leg.trip_id,
            "route": leg.route,
            "board_stop": tt.stop_names[leg.board_stop],
            "depart": format_time(leg.depart),
            "alight_stop": tt.stop_names[leg.alight_stop],
            "arrive": format_time(leg.arrive),
            "stops": leg.hops,
        }
    return {
        "type": "walk",
        "from_stop": tt.stop_names[leg.from_stop],
        "to_stop": tt.stop_names[leg.to_stop],
        "depart": format_time(leg.depart),
        "arrive": format_time(leg.arrive),
    }


def format_journey(tt, j: Journey, min_change: int) -> str:
    lines = []
    minutes = (j.arrive - j.first_departure) // 60
    if not j.legs:
        return "You are already at the destination."
    lines.append(
        f"Depart {format_time(j.first_departure)}, arrive {format_time(j.arrive)} "
        f"({minutes} min, {j.changes} change{'s' if j.changes != 1 else ''})")
    rides_seen = 0
    for leg in j.legs:
        if isinstance(leg, Ride):
            if rides_seen:
                prev_stop = _previous_alight(j, leg)
                wait = (leg.depart - prev_stop[1]) // 60
                lines.append(f"    Change at {tt.stop_names[leg.board_stop]}: "
                             f"arrive {format_time(prev_stop[1])}, "
                             f"next bus {format_time(leg.depart)} "
                             f"(waits {wait} min, minimum change {min_change // 60} min)")
            rides_seen += 1
            lines.append(f"  Bus {leg.route} [{leg.trip_id}] "
                         f"{format_time(leg.depart)} {tt.stop_names[leg.board_stop]} "
                         f"-> {format_time(leg.arrive)} {tt.stop_names[leg.alight_stop]} "
                         f"({leg.hops} stop{'s' if leg.hops != 1 else ''})")
        else:
            lines.append(f"  Walk {format_time(leg.depart)} {tt.stop_names[leg.from_stop]} "
                         f"-> {format_time(leg.arrive)} {tt.stop_names[leg.to_stop]}")
    return "\n".join(lines)


def _previous_alight(j: Journey, ride: Ride):
    """The arrival that comes just before `ride` in the journey."""
    idx = next(i for i, leg in enumerate(j.legs) if leg is ride)
    prev = j.legs[idx - 1]
    return (prev.alight_stop if isinstance(prev, Ride) else prev.to_stop,
            prev.arrive)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="busplanner",
                                 description="Earliest-arrival bus journey planner (GTFS).")
    ap.add_argument("feed", help="folder containing the GTFS text files")
    ap.add_argument("--from", dest="origin", required=True, help="start stop id or name")
    ap.add_argument("--to", dest="dest", required=True, help="destination stop id or name")
    ap.add_argument("--depart", required=True,
                    help="'YYYY-MM-DD HH:MM' or 'HH:MM' (today) — earliest departure")
    ap.add_argument("--min-change", type=float, default=3.0,
                    help="minutes needed between buses (default 3)")
    ap.add_argument("--horizon-hours", type=float, default=24.0,
                    help="how far after departure to look (default 24)")
    ap.add_argument("--max-walk-min", type=float, default=15.0,
                    help="longest walk, in minutes, that chains several transfers (default 15)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    args = ap.parse_args(argv)

    try:
        t0 = time.perf_counter()
        tt = load_feed(args.feed, max_walk=int(args.max_walk_min * 60))
        load_s = time.perf_counter() - t0

        day, depart = parse_depart(args.depart, date.today())
        origins = resolve_stops(tt, args.origin)
        dests = resolve_stops(tt, args.dest)
        min_change = int(round(args.min_change * 60))
        horizon = int(args.horizon_hours * 3600)

        t1 = time.perf_counter()
        journey = plan(tt, origins, dests, depart, day, min_change, horizon)
        query_ms = (time.perf_counter() - t1) * 1000
        reason = None
        if journey is None:
            reason = explain_no_journey(tt, origins, dests, depart, day, min_change, horizon)
    except (FeedError, LookupError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        out = {
            "from": args.origin, "to": args.dest,
            "depart": f"{day.isoformat()} {format_time(depart)}",
            "found": journey is not None,
        }
        if journey is not None:
            out["arrive"] = format_time(journey.arrive)
            out["changes"] = journey.changes
            out["legs"] = [_leg_dict(tt, leg) for leg in journey.legs]
        else:
            out["reason"] = reason
        if tt.warnings:
            out["feed_warnings"] = tt.warnings[:20]
        print(json.dumps(out, indent=2))
        return 0 if journey is not None else 1

    header = f"{args.origin} -> {args.dest}, leaving {day.isoformat()} {format_time(depart)}"
    print(header)
    if len(origins) > 1 or len(dests) > 1:
        print(f"  (using {len(origins)} departure and {len(dests)} arrival stop(s) with that name)")
    if journey is None:
        print(f"No journey found. {reason}")
        code = 1
    else:
        print(format_journey(tt, journey, min_change))
        code = 0
    print(f"[{tt.n_connections:,} connections; load {load_s:.2f}s; search {query_ms:.1f} ms]",
          file=sys.stderr)
    return code
