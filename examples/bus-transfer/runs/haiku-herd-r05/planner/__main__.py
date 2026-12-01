"""Command line.

  python3 -m planner BUNDLE_FILE
  python3 -m planner --feed DIR --from STOP --to STOP --depart TIME [--date YYYY-MM-DD]

Exit codes: 0 journey printed; 1 bad input (one message on stderr); 3 no journey (one line on stderr).
"""

import argparse
import sys

from .feed import FeedError, fmt_clock, load_bundle, load_feed_dir, parse_clock, parse_date
from .search import NoJourney, Planner, render


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        sys.stderr.write(f"error: {message}\n")
        sys.exit(1)


def main(argv=None):
    p = _Parser(prog="python3 -m planner", description="Earliest-arrival journey over bus timetables.")
    p.add_argument("bundle", nargs="?", help="one bundle file: the tables plus a [query] section")
    p.add_argument("--feed", metavar="DIR", help="folder with stops.txt, routes.txt, trips.txt, stop_times.txt")
    p.add_argument("--from", dest="start", metavar="STOP", help="start stop_id or stop_name")
    p.add_argument("--to", dest="end", metavar="STOP", help="destination stop_id or stop_name")
    p.add_argument("--depart", metavar="TIME", help="departure time: 08:30, 08:30:00 or 8:30am")
    p.add_argument("--date", metavar="YYYY-MM-DD", help="service date (uses calendar.txt when present)")
    args = p.parse_args(argv)

    try:
        if bool(args.bundle) == bool(args.feed):
            raise FeedError("give exactly one of a bundle file or --feed DIR")
        if args.feed:
            feed, query = load_feed_dir(args.feed)
        else:
            feed, query = load_bundle(args.bundle)
        start = args.start or query.get("from")
        end = args.end or query.get("to")
        depart_text = args.depart or query.get("depart")
        date_text = args.date or query.get("date")
        if not start:
            raise FeedError("no start stop: give --from STOP")
        if not end:
            raise FeedError("no destination: give --to STOP")
        if not depart_text:
            raise FeedError("no departure time: give --depart TIME")
        depart = parse_clock(depart_text, "departure time")
        day = parse_date(date_text) if date_text else None
        src = feed.resolve(start, "start")
        dst = feed.resolve(end, "destination")
        planner = Planner(feed, day)
    except FeedError as e:
        sys.stderr.write(f"error: {e}\n")
        return 1
    except Exception as e:  # any other failure while reading input: one clear line, no traceback
        sys.stderr.write(f"error: cannot read the input ({e.__class__.__name__}: {e})\n")
        return 1

    try:
        journey = planner.query(src, dst, depart)
    except NoJourney:
        sys.stderr.write(f"no journey from {start} to {end} departing {fmt_clock(depart)}\n")
        return 3
    sys.stdout.write(render(journey))
    return 0


if __name__ == "__main__":
    sys.exit(main())
