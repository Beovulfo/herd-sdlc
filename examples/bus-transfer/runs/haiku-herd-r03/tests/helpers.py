"""Shared test helpers: random networks, a brute-force oracle, leg checks.

The oracle and the leg checker use only the generated model, never the
planner's code, so they can disagree with it.
"""

import json
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from busplanner import plan  # noqa: E402
from busplanner.timetable import format_time  # noqa: E402

INF = float("inf")


def fmt_full(seconds):
    """Always HH:MM:SS."""
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def trip_pairs(rng, path_len, start):
    """(arrive, depart) seconds per stop; whole minutes, non-decreasing."""
    pairs = []
    arrive = start
    for position in range(path_len):
        depart = arrive + 60 * rng.choice([0, 0, 1, 2, 4])
        pairs.append((arrive, depart))
        if position < path_len - 1:
            arrive = depart + 60 * rng.choice([0, 1, 2, 3, 5, 8, 12, 20])
    return pairs


def random_model(rng, n_stops, n_routes, max_path, max_trips, overnight=False):
    """A model: {'n_stops', 'routes': [(rid, path, [(tid, pairs), ...])]}."""
    routes = []
    trip_no = 0
    for r in range(n_routes):
        path = [rng.randrange(n_stops) for _ in range(rng.randint(1, max_path))]
        trips = []
        for _ in range(rng.randint(0, max_trips)):
            low, high = (22 * 60, 26 * 60) if overnight else (0, 24 * 60)
            start = 60 * rng.randrange(low, high)
            trips.append((f"T{trip_no}", trip_pairs(rng, len(path), start)))
            trip_no += 1
        routes.append((f"R{r}", path, trips))
    return {"n_stops": n_stops, "routes": routes}


def network_of(model, seconds=False):
    """The JSON network for a model; stops are S0.., named 'Name 0'..."""
    fmt = fmt_full if seconds else format_time
    stops = [{"id": f"S{i}", "name": f"Name {i}"} for i in range(model["n_stops"])]
    routes = []
    for rid, path, trips in model["routes"]:
        trip_list = []
        for tid, pairs in trips:
            times = []
            for arrive, depart in pairs:
                if arrive == depart:
                    times.append(fmt(arrive))
                else:
                    times.append({"arrive": fmt(arrive), "depart": fmt(depart)})
            trip_list.append({"id": tid, "times": times})
        routes.append({"id": rid, "stops": [f"S{s}" for s in path], "trips": trip_list})
    return {"stops": stops, "routes": routes}


def flat_trips(model):
    """[(route id, trip id, path, pairs)] for every trip of the model."""
    return [
        (rid, tid, path, pairs)
        for rid, path, trips in model["routes"]
        for tid, pairs in trips
    ]


def oracle(model, origin, dest, depart, min_transfer):
    """Earliest arrival at dest by fixpoint over (trip, position) labels.

    A rider boards trip t at position p if they start at origin at or after
    depart, or if they reached that stop on another trip at least
    min_transfer before the departure. Labels only decrease, so iterating to
    a fixpoint gives the earliest arrival. Returns None when unreachable.
    """
    trips = flat_trips(model)
    label = {}

    def stop_at(trip_index, position):
        return trips[trip_index][2][position]

    changed = True
    while changed:
        changed = False
        for t, (_, _, path, pairs) in enumerate(trips):
            for p in range(len(path) - 1):
                stop, dep = path[p], pairs[p][1]
                boardable = stop == origin and dep >= depart
                if not boardable:
                    boardable = any(
                        t2 != t and stop_at(t2, q2) == stop and arrive + min_transfer <= dep
                        for (t2, q2), arrive in label.items()
                    )
                if boardable:
                    for q in range(p + 1, len(path)):
                        arrive = pairs[q][0]
                        if label.get((t, q), INF) > arrive:
                            label[(t, q)] = arrive
                            changed = True
    arrivals = [a for (t, q), a in label.items() if stop_at(t, q) == dest]
    return min(arrivals) if arrivals else None


def check_journey(model, journey, origin, dest, depart, min_transfer):
    """Assert every leg is a real timetable ride and the chain is valid.

    Returns nothing; raises AssertionError with a reason on failure.
    """
    flat = {tid: (rid, path, pairs) for rid, tid, path, pairs in flat_trips(model)}
    if not journey.legs:
        assert origin == dest, "empty journey for different stops"
        assert journey.arrival == depart
        return
    previous = None
    for number, leg in enumerate(journey.legs):
        assert leg.trip in flat, f"unknown trip {leg.trip}"
        rid, path, pairs = flat[leg.trip]
        assert leg.route == rid, f"leg {leg.trip} is on route {rid}, not {leg.route}"
        board, alight = int(leg.board[1:]), int(leg.alight[1:])
        ok = any(
            path[p] == board and pairs[p][1] == leg.board_time
            and any(path[q] == alight and pairs[q][0] == leg.alight_time
                    for q in range(p + 1, len(path)))
            for p in range(len(path))
        )
        assert ok, f"leg {number} {leg} is not a ride of {leg.trip}"
        if previous is None:
            assert leg.board == f"S{origin}", "first leg does not start at origin"
            assert leg.board_time >= depart, "first leg leaves before departure"
        else:
            assert previous.alight == leg.board, "legs do not meet at a stop"
            assert previous.trip != leg.trip, "consecutive legs on the same trip"
            assert previous.alight_time + min_transfer <= leg.board_time, (
                f"change at {leg.board} has less than {min_transfer} s"
            )
        previous = leg
    assert journey.legs[-1].alight == f"S{dest}", "last leg does not end at destination"
    assert journey.arrival == journey.legs[-1].alight_time, "arrival differs from last leg"


def planned(model, origin, dest, depart, min_transfer):
    """Plan with the library on a model (ints in, Journey out)."""
    network = network_of(model)
    return plan(network, f"S{origin}", f"S{dest}", depart, min_transfer=min_transfer)


def run_cli(*args, cwd=ROOT):
    return subprocess.run(
        [sys.executable, "-m", "busplanner", *map(str, args)],
        cwd=cwd, capture_output=True, text=True, timeout=300,
    )


def write_json(path, data):
    Path(path).write_text(json.dumps(data), encoding="utf-8")
    return path


_BIG = None


def big_model():
    """2000 stops, 150 routes chained end to end, 400 trips each (~60000 trips).

    Route r serves stops 9r..9r+9 (mod 2000), so consecutive routes share a
    stop and every journey along the chain needs changes.
    """
    global _BIG
    if _BIG is None:
        rng = random.Random(2024)
        routes = []
        for r in range(150):
            path = [(9 * r + j) % 2000 for j in range(10)]
            trips = []
            for t in range(400):
                start = 60 * rng.randrange(0, 24 * 60)
                trips.append((f"B{r}-{t}", trip_pairs(rng, len(path), start)))
            routes.append((f"BR{r}", path, trips))
        _BIG = {"n_stops": 2000, "routes": routes}
    return _BIG
