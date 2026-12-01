"""Tests for the bus journey planner.

Run with:  python3 -m unittest discover -s tests -v
"""

import heapq
import itertools
import os
import random
import tempfile
import unittest
from collections import defaultdict
from datetime import date

from busplanner import Ride, Walk, explain_no_journey, load_feed, plan
from busplanner.cli import resolve_stops
from busplanner.gtfs import DAY, parse_clock

DAILY = "ALL"
FRIDAY = date(2026, 12, 4)       # a Friday
SATURDAY = date(2026, 12, 5)
SUNDAY = date(2026, 12, 6)


def hms(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def hm(text: str) -> int:
    return parse_clock(text)


class Feed:
    """Builds a GTFS feed folder in a temporary directory."""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = self._tmp.name
        self.stops = []           # (id, name)
        self.trips = []           # (trip_id, service, [(stop, arr, dep)])
        self.calendar = []        # lines
        self.calendar_dates = []  # lines
        self.frequencies = []
        self.transfers = []
        self.routes = {}          # route_id -> short name

    def stop(self, sid, name=None):
        self.stops.append((sid, name or sid))
        return self

    def trip(self, trip_id, stop_times, service=DAILY, route=None):
        """stop_times: list of (stop_id, arrival seconds, departure seconds)."""
        route = route or f"R_{trip_id}"
        self.routes[route] = route
        self.trips.append((trip_id, route, service, stop_times))
        return self

    def simple_trip(self, trip_id, legs, service=DAILY, route=None):
        """legs: list of (stop_id, seconds); arrival = departure = seconds."""
        return self.trip(trip_id, [(s, t, t) for s, t in legs], service, route)

    def weekday_service(self, service="WKD", start="20260101", end="20271231"):
        self.calendar.append(f"{service},1,1,1,1,1,0,0,{start},{end}")

    def daily_service(self, service=DAILY, start="20260101", end="20271231"):
        self.calendar.append(f"{service},1,1,1,1,1,1,1,{start},{end}")

    def write(self):
        def w(name, lines):
            with open(os.path.join(self.folder, name), "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")

        w("stops.txt", ["stop_id,stop_name,stop_lat,stop_lon"] +
          [f"{sid},{name},0,0" for sid, name in self.stops])
        w("routes.txt", ["route_id,route_short_name,route_type"] +
          [f"{r},{r},3" for r in self.routes])
        w("trips.txt", ["route_id,service_id,trip_id"] +
          [f"{r},{svc},{tid}" for tid, r, svc, _ in self.trips])
        rows = ["trip_id,arrival_time,departure_time,stop_id,stop_sequence"]
        for tid, _, _, times in self.trips:
            for seq, (sid, arr, dep) in enumerate(times, start=1):
                rows.append(f"{tid},{hms(arr)},{hms(dep)},{sid},{seq}")
        w("stop_times.txt", rows)
        if self.calendar:
            w("calendar.txt", ["service_id,monday,tuesday,wednesday,thursday,friday,"
                               "saturday,sunday,start_date,end_date"] + self.calendar)
        if self.calendar_dates:
            w("calendar_dates.txt", ["service_id,date,exception_type"] + self.calendar_dates)
        if self.frequencies:
            w("frequencies.txt", ["trip_id,start_time,end_time,headway_secs"] + self.frequencies)
        if self.transfers:
            w("transfers.txt", ["from_stop_id,to_stop_id,transfer_type,min_transfer_time"]
              + self.transfers)
        return self

    def load(self):
        self.write()
        return load_feed(self.folder)


def basic_feed():
    """A-B-C line at 08:00, then C-D line leaving C three minutes later."""
    f = Feed()
    for sid in "ABCD":
        f.stop(sid)
    f.daily_service()
    f.simple_trip("T1", [("A", hm("08:00")), ("B", hm("08:10")), ("C", hm("08:20"))])
    f.simple_trip("T2", [("C", hm("08:23")), ("D", hm("08:40"))])
    f.simple_trip("T3", [("C", hm("08:30")), ("D", hm("08:45"))])
    return f


class PlannerTests(unittest.TestCase):

    def setUp(self):
        self._feeds = []

    def tearDown(self):
        for f in self._feeds:
            f._tmp.cleanup()

    def load(self, feed):
        self._feeds.append(feed)
        return feed.load()

    def journey(self, tt, origin, dest, day, depart, min_change=180, horizon=DAY):
        o = resolve_stops(tt, origin)
        d = resolve_stops(tt, dest)
        return plan(tt, o, d, depart, day, min_change, horizon)

    def test_direct_journey(self):
        tt = self.load(basic_feed())
        j = self.journey(tt, "A", "C", FRIDAY, hm("07:59"))
        self.assertIsNotNone(j)
        self.assertEqual(j.arrive, hm("08:20"))
        self.assertEqual(j.changes, 0)
        self.assertEqual(len(j.legs), 1)
        ride = j.legs[0]
        self.assertIsInstance(ride, Ride)
        self.assertEqual(ride.hops, 2)

    def test_change_needs_minimum_time(self):
        tt = self.load(basic_feed())
        # Arriving at C at 08:20; T2 leaves at 08:23, exactly 3 min later: allowed.
        j = self.journey(tt, "A", "D", FRIDAY, hm("07:59"), min_change=180)
        self.assertEqual(j.arrive, hm("08:40"))
        self.assertEqual(j.changes, 1)
        # With a 4-minute minimum, T2 is too soon and T3 (08:30) is used.
        j = self.journey(tt, "A", "D", FRIDAY, hm("07:59"), min_change=240)
        self.assertEqual(j.arrive, hm("08:45"))

    def test_staying_on_the_bus_needs_no_change_time(self):
        tt = self.load(basic_feed())
        j = self.journey(tt, "A", "C", FRIDAY, hm("07:59"), min_change=3600)
        self.assertEqual(j.arrive, hm("08:20"))
        self.assertEqual(j.changes, 0)

    def test_earliest_arrival_not_fewest_changes(self):
        f = basic_feed()
        f.stop("E")
        f.simple_trip("T4", [("A", hm("08:01")), ("E", hm("08:05")), ("D", hm("08:30"))])
        tt = self.load(f)
        j = self.journey(tt, "A", "D", FRIDAY, hm("07:59"))
        self.assertEqual(j.arrive, hm("08:30"))
        self.assertEqual(j.changes, 0)

    def test_departure_time_is_respected(self):
        tt = self.load(basic_feed())
        j = self.journey(tt, "A", "C", FRIDAY, hm("08:01"))
        # The 08:00 bus is gone, so the next day's 08:00 bus is used.
        self.assertEqual(j.first_departure, DAY + hm("08:00"))
        self.assertEqual(j.arrive, DAY + hm("08:20"))

    def test_unreachable_direction(self):
        tt = self.load(basic_feed())
        self.assertIsNone(self.journey(tt, "D", "A", FRIDAY, hm("07:00"), horizon=3600))

    def test_no_departure_message(self):
        tt = self.load(basic_feed())
        o = resolve_stops(tt, "D")
        d = resolve_stops(tt, "A")
        # D has no buses leaving it at all.
        msg = explain_no_journey(tt, o, d, hm("07:00"), FRIDAY, 180, 3600)
        self.assertIn("No bus leaves the departure stop", msg)

    def test_no_link_message(self):
        f = basic_feed()
        f.stop("E")                     # served by nothing
        tt = self.load(f)
        o = resolve_stops(tt, "A")
        d = resolve_stops(tt, "E")
        self.assertIsNone(plan(tt, o, d, hm("07:00"), FRIDAY, 180, 3600))
        msg = explain_no_journey(tt, o, d, hm("07:00"), FRIDAY, 180, 3600)
        self.assertIn("No bus connection links these stops", msg)

    def test_reachable_only_earlier_message(self):
        f = basic_feed()
        f.stop("X")
        f.simple_trip("T9", [("A", hm("08:30")), ("X", hm("08:40"))])  # a bus leaves A in the window
        tt = self.load(f)
        o = resolve_stops(tt, "A")
        d = resolve_stops(tt, "C")
        # From 08:05 with a 1 h window: the 08:00 bus is gone and the link needs
        # that bus, so the message should say the link exists but not after 08:05.
        self.assertIsNone(plan(tt, o, d, hm("08:05"), FRIDAY, 180, 3600))
        msg = explain_no_journey(tt, o, d, hm("08:05"), FRIDAY, 180, 3600)
        self.assertIn("none can get you there after 08:05", msg)
        self.assertIn("08:00", msg)

    def test_weekday_calendar_and_exception(self):
        f = Feed()
        for sid in "AB":
            f.stop(sid)
        f.weekday_service("WKD")
        f.simple_trip("T1", [("A", hm("08:00")), ("B", hm("08:20"))], service="WKD")
        f.calendar_dates.append("WKD,20261205,1")   # extra Saturday service
        tt = self.load(f)
        self.assertIsNotNone(self.journey(tt, "A", "B", FRIDAY, hm("07:00")))
        self.assertIsNone(self.journey(tt, "A", "B", SUNDAY, hm("07:00"), horizon=3600))
        sat = self.journey(tt, "A", "B", SATURDAY, hm("07:00"), horizon=3600)
        self.assertIsNotNone(sat)
        self.assertEqual(sat.arrive, hm("08:20"))

    def test_calendar_removal(self):
        f = Feed()
        for sid in "AB":
            f.stop(sid)
        f.daily_service()
        f.simple_trip("T1", [("A", hm("08:00")), ("B", hm("08:20"))])
        f.calendar_dates.append(f"{DAILY},20261204,2")  # no service on the Friday
        tt = self.load(f)
        j = self.journey(tt, "A", "B", FRIDAY, hm("07:00"), horizon=3600)
        self.assertIsNone(j)

    def test_overnight_trip_after_midnight(self):
        f = Feed()
        for sid in "AB":
            f.stop(sid)
        f.daily_service()
        f.simple_trip("N1", [("A", hm("24:10")), ("B", hm("24:40"))])
        tt = self.load(f)
        j = self.journey(tt, "A", "B", FRIDAY, hm("23:30"))
        self.assertEqual(j.first_departure, hm("24:10"))
        self.assertEqual(j.arrive, hm("24:40"))

    def test_previous_service_day_overnight_run(self):
        """A bus that leaves at 00:20 on the service day before is still usable."""
        f = Feed()
        for sid in "AB":
            f.stop(sid)
        f.daily_service()
        f.simple_trip("N1", [("A", hm("24:20")), ("B", hm("24:40"))])
        tt = self.load(f)
        # The run belongs to Thursday's service and departs 00:20 Friday.
        j = self.journey(tt, "A", "B", FRIDAY, hm("00:10"))
        self.assertEqual(j.first_departure, hm("00:20"))
        self.assertEqual(j.arrive, hm("00:40"))

    def test_frequency_headway(self):
        f = Feed()
        for sid in "AB":
            f.stop(sid)
        f.daily_service()
        f.simple_trip("F1", [("A", hm("07:00")), ("B", hm("07:10"))])
        f.frequencies.append("F1,07:00:00,08:00:00,600")
        tt = self.load(f)
        j = self.journey(tt, "A", "B", FRIDAY, hm("07:05"))
        self.assertEqual(j.first_departure, hm("07:10"))
        self.assertEqual(j.arrive, hm("07:20"))
        # The last run of the frequency block leaves 07:50.
        j = self.journey(tt, "A", "B", FRIDAY, hm("07:45"))
        self.assertEqual(j.first_departure, hm("07:50"))

    def test_walking_transfer(self):
        f = Feed()
        for sid in ["A", "B", "C", "X", "D"]:
            f.stop(sid)
        f.daily_service()
        f.simple_trip("T1", [("A", hm("08:00")), ("C", hm("08:20"))])
        f.simple_trip("T2", [("X", hm("08:30")), ("D", hm("08:50"))])
        f.transfers.append("C,X,2,120")
        tt = self.load(f)
        j = self.journey(tt, "A", "D", FRIDAY, hm("07:50"))
        self.assertEqual(j.arrive, hm("08:50"))
        self.assertEqual([type(leg) for leg in j.legs], [Ride, Walk, Ride])
        # Without the walk link there is no way to D.
        f2 = Feed()
        for sid in ["A", "C", "X", "D"]:
            f2.stop(sid)
        f2.daily_service()
        f2.simple_trip("T1", [("A", hm("08:00")), ("C", hm("08:20"))])
        f2.simple_trip("T2", [("X", hm("08:30")), ("D", hm("08:50"))])
        tt2 = self.load(f2)
        self.assertIsNone(self.journey(tt2, "A", "D", FRIDAY, hm("07:50"), horizon=3600))

    def test_walk_chain_capped_but_explicit_transfer_kept(self):
        def build(transfers):
            f = Feed()
            for sid in ["A", "P", "Q", "R", "D"]:
                f.stop(sid)
            f.daily_service()
            f.simple_trip("T1", [("A", hm("08:00")), ("P", hm("08:10"))])
            f.simple_trip("T2", [("R", hm("08:40")), ("D", hm("08:50"))])
            f.transfers.extend(transfers)
            return f

        # P -> Q -> R by two 10-minute walks is 20 min: longer than the 15 min cap.
        chained_feed = build(["P,Q,2,600", "Q,R,2,600"])
        chained = self.load(chained_feed)
        self.assertIsNone(self.journey(chained, "A", "D", FRIDAY, hm("07:50"), horizon=3600))
        wide = load_feed(chained_feed.folder, max_walk=2000)
        self.assertEqual(self.journey(wide, "A", "D", FRIDAY, hm("07:50")).arrive, hm("08:50"))

        # A single explicit 20-minute transfer is kept whatever the cap.
        direct = self.load(build(["P,R,2,1200"]))
        self.assertEqual(self.journey(direct, "A", "D", FRIDAY, hm("07:50")).arrive, hm("08:50"))

    def test_walk_too_slow_for_next_bus(self):
        f = Feed()
        for sid in ["A", "C", "X", "D"]:
            f.stop(sid)
        f.daily_service()
        f.simple_trip("T1", [("A", hm("08:00")), ("C", hm("08:20"))])
        f.simple_trip("T2", [("X", hm("08:22")), ("D", hm("08:50"))])
        f.transfers.append("C,X,2,120")   # arrive X 08:22, bus leaves 08:22 -> too soon
        tt = self.load(f)
        j = self.journey(tt, "A", "D", FRIDAY, hm("07:50"), horizon=3600)
        self.assertIsNone(j)

    def test_origin_is_destination(self):
        tt = self.load(basic_feed())
        j = self.journey(tt, "A", "A", FRIDAY, hm("07:00"))
        self.assertEqual(j.legs, ())

    def test_zero_change_time_rejected(self):
        tt = self.load(basic_feed())
        with self.assertRaises(ValueError):
            self.journey(tt, "A", "C", FRIDAY, hm("07:00"), min_change=0)

    def test_unknown_stop_suggests_names(self):
        tt = self.load(basic_feed())
        with self.assertRaises(LookupError) as ctx:
            resolve_stops(tt, "Centrl")
        self.assertIn("no stop matches", str(ctx.exception))

    def test_same_name_stops_are_all_used(self):
        f = Feed()
        f.stop("A1", "Market").stop("A2", "Market").stop("B", "Far")
        f.daily_service()
        f.simple_trip("T1", [("A2", hm("08:00")), ("B", hm("08:20"))])
        tt = self.load(f)
        self.assertEqual(len(resolve_stops(tt, "market")), 2)
        self.assertIsNotNone(self.journey(tt, "Market", "Far", FRIDAY, hm("07:00")))


# ---------------------------------------------------------------------------
# Randomised comparison with an independent brute-force search.
# ---------------------------------------------------------------------------

def oracle(trips, foot, origins, dests, depart, slack):
    """Earliest arrival by Dijkstra over bus positions, walking chained explicitly.

    Node kinds (the heap time is the node's time):
      ("at", s, t)       at stop s and ready to board from t (already includes the change time)
      ("on", ti, p, b)   riding trip ti at position p, boarded at position b; time = its time there
      ("walk", s, t)     at stop s at time t, may walk (walks may be chained)
      ("arr", s, t)      arrived at stop s at time t; an answer if s is a destination
    """
    by_stop = defaultdict(list)
    for ti, (stops, arrs, deps) in enumerate(trips):
        for p in range(len(stops) - 1):
            by_stop[stops[p]].append((ti, p))
    counter = itertools.count()
    pq = []
    seen = set()
    at_done = set()
    walk_done = set()

    def push(t, node):
        heapq.heappush(pq, (t, next(counter), node))

    cap = depart + 10 * DAY
    for o in origins:
        push(depart, ("at", o, depart))
        push(depart, ("walk", o, depart))
    while pq:
        t, _, node = heapq.heappop(pq)
        if t > cap:
            return None
        kind = node[0]
        if kind == "arr":
            if node[1] in dests:
                return t
            continue
        if node in seen:
            continue
        seen.add(node)
        # Heap order means the first visit to a stop is its earliest.  An earlier
        # arrival can do everything a later one can, so later visits are skipped.
        if kind == "at":
            if node[1] in at_done:
                continue
            at_done.add(node[1])
            for ti, p in by_stop[node[1]]:
                dep = trips[ti][2][p]
                if dep >= t:
                    push(dep, ("on", ti, p, p, dep))
        elif kind == "walk":
            s = node[1]
            if s in walk_done:
                continue
            walk_done.add(s)
            for s2, d in foot[s]:
                push(t + d, ("arr", s2, t + d))
                push(t + d + slack, ("at", s2, t + d + slack))
                push(t + d, ("walk", s2, t + d))
        else:
            _, ti, p, b = node[:4]
            stops, arrs, deps = trips[ti]
            if p > b:               # may alight here (not at the boarding stop)
                s = stops[p]
                push(t, ("arr", s, t))
                push(t + slack, ("at", s, t + slack))
                push(t, ("walk", s, t))
            if p + 1 < len(stops):  # stay on the bus
                push(arrs[p + 1], ("on", ti, p + 1, b, arrs[p + 1]))
    return None


def _random_feed(rng):
    n_stops = rng.randint(4, 8)
    stops = [f"s{i}" for i in range(n_stops)]
    trips = []
    for t in range(rng.randint(3, 12)):
        k = rng.randint(2, min(5, n_stops))
        seq = rng.sample(stops, k)
        cur = rng.randint(0, 3 * 3600)
        arrs, deps = [], []
        for i in range(k):
            if i > 0:
                cur += rng.randint(60, 900)
            arrs.append(cur)
            cur += rng.choice([0, 30, 60, 120])
            deps.append(cur)
        trips.append((seq, arrs, deps))
    foot = {s: [] for s in stops}
    for a in stops:
        for b in stops:
            if a != b and rng.random() < 0.2:
                foot[a].append((b, rng.randint(60, 300)))
    return stops, trips, foot


def _write_random_feed(folder, stops, trips, foot):
    with open(os.path.join(folder, "stops.txt"), "w") as fh:
        fh.write("stop_id,stop_name\n" + "".join(f"{s},{s}\n" for s in stops))
    with open(os.path.join(folder, "routes.txt"), "w") as fh:
        fh.write("route_id\n" + "".join(f"R{i}\n" for i in range(len(trips))))
    with open(os.path.join(folder, "trips.txt"), "w") as fh:
        fh.write("route_id,service_id,trip_id\n"
                 + "".join(f"R{i},ALL,T{i}\n" for i in range(len(trips))))
    rows = ["trip_id,arrival_time,departure_time,stop_id,stop_sequence"]
    for i, (seq, arrs, deps) in enumerate(trips):
        for p, s in enumerate(seq):
            rows.append(f"T{i},{hms(arrs[p])},{hms(deps[p])},{s},{p + 1}")
    with open(os.path.join(folder, "stop_times.txt"), "w") as fh:
        fh.write("\n".join(rows) + "\n")
    with open(os.path.join(folder, "calendar.txt"), "w") as fh:
        # Only one service day, so the oracle needs no day-to-day wrap-around.
        fh.write("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
                 "start_date,end_date\nALL,1,1,1,1,1,1,1,20261204,20261204\n")
    rows = ["from_stop_id,to_stop_id,transfer_type,min_transfer_time"]
    for a, lst in foot.items():
        for b, secs in lst:
            rows.append(f"{a},{b},2,{secs}")
    with open(os.path.join(folder, "transfers.txt"), "w") as fh:
        fh.write("\n".join(rows) + "\n")


def _check_journey_legs(tt, j, origin, dest, min_change):
    """Structural checks on a returned journey."""
    legs = j.legs
    cur_stop = origin
    cur_time = j.depart
    prev_leg = None
    for leg in legs:
        if isinstance(leg, Walk):
            assert leg.from_stop == cur_stop
            assert leg.depart >= cur_time
            assert leg.arrive >= leg.depart
            cur_stop, cur_time = leg.to_stop, leg.arrive
        else:
            assert leg.board_stop == cur_stop
            if prev_leg is not None:
                gap = leg.depart - cur_time
                assert gap >= min_change, f"change too short: {gap}"
            assert leg.depart >= cur_time
            assert leg.arrive >= leg.depart
            assert leg.hops >= 1
            cur_stop, cur_time = leg.alight_stop, leg.arrive
        prev_leg = leg
    assert cur_stop == dest
    assert cur_time == j.arrive


class RandomisedTests(unittest.TestCase):

    def test_matches_brute_force_on_random_networks(self):
        checked = found = 0
        for seed in range(400):
            rng = random.Random(seed)
            stops, trips, foot = _random_feed(rng)
            with tempfile.TemporaryDirectory() as folder:
                _write_random_feed(folder, stops, trips, foot)
                tt = load_feed(folder, max_walk=10 ** 9)   # oracle chains walks without a cap
                for _ in range(6):
                    o, d = rng.sample(stops, 2)
                    depart = rng.randint(0, 4 * 3600)
                    slack = rng.choice([60, 120, 180, 300])
                    expected = oracle(trips, foot, [o], [d], depart, slack)
                    got = plan(tt, [tt.stop_index[o]], [tt.stop_index[d]], depart,
                               FRIDAY, slack, horizon=10 * DAY)
                    checked += 1
                    if expected is None:
                        self.assertIsNone(got, f"seed {seed}: expected no journey")
                        continue
                    found += 1
                    self.assertIsNotNone(got, f"seed {seed}: expected arrival {expected}")
                    self.assertEqual(got.arrive, expected, f"seed {seed} {o}->{d} @{depart}")
                    _check_journey_legs(tt, got, tt.stop_index[o], tt.stop_index[d], slack)
        self.assertGreater(found, 300)      # the test must exercise real journeys
        self.assertGreater(checked - found, 50)


if __name__ == "__main__":
    unittest.main()
