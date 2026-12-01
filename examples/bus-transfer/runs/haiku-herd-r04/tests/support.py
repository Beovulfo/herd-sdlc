"""Test helpers: data generators, a plain oracle and an output checker.

Nothing here imports busplanner, so the oracle and the checker are independent of the program.
Data is plain: {"stops": {id: name}, "trips": [(trip_id, route, [(stop, seconds), ...]), ...]}.
"""

import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INF = float("inf")


def clock(seconds, always_seconds=False):
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if secs or always_seconds:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{hours:02d}:{minutes:02d}"


def to_text(data, always_seconds=False):
    lines = []
    for stop_id, name in data["stops"].items():
        lines.append(f"stop {stop_id}" if name == stop_id else f"stop {stop_id} {name}")
    for trip_id, route, stop_times in data["trips"]:
        lines.append(f"route {route}")
        pairs = " ".join(f"{s} {clock(t, always_seconds)}" for s, t in stop_times)
        lines.append(f"trip {trip_id} {pairs}")
    return "\n".join(lines) + "\n"


def oracle(data, origin, dest, depart, margin):
    """Earliest arrival at dest, or None. Plain fixpoint over trips, no shared code with the program."""
    if origin == dest:
        return depart
    arrive = {origin: depart - margin}  # ready to board at origin from depart on
    changed = True
    while changed:
        changed = False
        for _, _, stop_times in data["trips"]:
            boarded = False
            last = len(stop_times) - 1
            for i, (stop, t) in enumerate(stop_times):
                if boarded:
                    if t < arrive.get(stop, INF):
                        arrive[stop] = t
                        changed = True
                elif i < last and arrive.get(stop, INF) + margin <= t:
                    boarded = True
    result = arrive.get(dest, INF)
    return None if result == INF else result


def random_network(rng, shape, size):
    """Generate a network of one shape. size is a rough stop count."""
    stops = {}
    trips = []
    n = max(2, size)
    ids = [f"S{i}" for i in range(n)]
    for i, sid in enumerate(ids):
        stops[sid] = f"Stop {i}" if rng.random() < 0.6 else sid

    def step():
        roll = rng.random()
        if roll < 0.15:
            return 0  # zero-length ride
        return rng.randint(1, 900)

    count = rng.randint(0, 3 * n)
    for number in range(count):
        route = f"R{rng.randint(0, max(1, n // 3))}"
        start = rng.randint(0, 26 * 3600)
        if rng.random() < 0.2:
            start = 8 * 3600  # simultaneous departures
        if shape == "line":
            a = rng.randrange(n)
            b = rng.randint(a, n - 1)
            if a == b:
                b = min(n - 1, a + 1)
            path = list(range(a, b + 1)) if a < b else [a, a - 1] if a > 0 else [a, 1]
        elif shape == "star":
            hub = 0
            spoke = rng.randint(1, n - 1)
            path = [spoke, hub, rng.randint(1, n - 1)]
        elif shape == "grid":
            width = max(2, int(n ** 0.5))
            cell = rng.randrange(n)
            path = [cell]
            for _ in range(rng.randint(1, 6)):
                row, col = divmod(path[-1], width)
                options = []
                if row > 0: options.append((row - 1) * width + col)
                if row < n // width - 1: options.append((row + 1) * width + col)
                if col > 0: options.append(row * width + col - 1)
                if col < width - 1 and row * width + col + 1 < n: options.append(row * width + col + 1)
                if not options:
                    break
                path.append(rng.choice(options))
        elif shape == "loop":
            cycle = list(range(n))
            k = rng.randint(2, n)
            path = [cycle[(number + j) % n] for j in range(k)]
            start = rng.randint(23 * 3600, 24 * 3600 + 3600)  # runs past midnight
        else:  # random
            path = [rng.randrange(n) for _ in range(rng.randint(2, 6))]
        if len(path) < 2:
            continue
        stop_times = []
        now = start
        for position, index in enumerate(path):
            if position:
                now += step()
            stop_times.append((ids[index], now))
        trips.append((f"T{number}", route, stop_times))
    return {"stops": stops, "trips": trips}


def ladder(layers):
    """Two stops per layer, four trips between neighbouring layers: exponentially many paths."""
    stops = {}
    trips = []
    for layer in range(layers + 1):
        for side in "XY":
            stops[f"{side}{layer}"] = f"{side}{layer}"
    t = 8 * 3600
    for layer in range(layers):
        for number, (a, b) in enumerate([("X", "X"), ("X", "Y"), ("Y", "X"), ("Y", "Y")]):
            trips.append((f"L{layer}-{number}", f"L{layer}", [(f"{a}{layer}", t + number * 60), (f"{b}{layer + 1}", t + 600 + number * 60)]))
        t += 900
    return {"stops": stops, "trips": trips}


def big_network(rng, stops_count=5000, trips_count=30000, stops_per_trip=20):
    """A generated network of about stops_count stops and trips_count trips (about 600000 stop times)."""
    stops = {f"S{i}": f"Stop {i}" for i in range(stops_count)}
    ids = list(stops)
    trips = []
    for number in range(trips_count):
        route = f"R{number % 400}"
        start = rng.randint(5 * 3600, 22 * 3600)
        cursor = rng.randrange(stops_count)
        stop_times = []
        now = start
        for position in range(stops_per_trip):
            if position:
                now += rng.randint(60, 240)
            stop_times.append((ids[cursor], now))
            cursor = (cursor + rng.randint(1, 40)) % stops_count
        trips.append((f"B{number}", route, stop_times))
    return {"stops": stops, "trips": trips}


def parse_output(text):
    """Read the CLI output into arrive, rides and changes, as printed. No program code is used."""
    arrive = None
    rides = []
    changes = []
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "arrive":
            arrive = parts[1]
        elif parts[0] == "ride":
            # ride ROUTE TRIP FROM DEP -> TO ARR
            rides.append((parts[1], parts[2], parts[3], parts[4], parts[6], parts[7]))
        elif parts[0] == "change":
            changes.append(parts[2])
        else:
            raise AssertionError(f"unexpected output line: {line!r}")
    return arrive, rides, changes


def seconds_of(text):
    fields = [int(x) for x in text.split(":")]
    while len(fields) < 3:
        fields.append(0)
    return fields[0] * 3600 + fields[1] * 60 + fields[2]


def check_output(data, text, origin, dest, depart, min_transfer_minutes):
    """Check the printed journey against the data. Returns a list of problems (empty = ok)."""
    problems = []
    arrive, rides, changes = parse_output(text)
    if arrive is None:
        return ["no arrive line"]
    if not rides:
        if origin != dest or seconds_of(arrive) != depart:
            problems.append("no rides but not a trivial journey")
        return problems
    if len(changes) != len(rides) - 1:
        problems.append("change count does not match ride count")
    if rides[0][2] != origin or rides[-1][4] != dest:
        problems.append("journey does not start or end at the asked stops")
    if seconds_of(rides[0][3]) < depart:
        problems.append("first bus leaves before the departure time")
    if seconds_of(rides[-1][5]) != seconds_of(arrive):
        problems.append("arrive line is not the last ride's arrival")
    trips = {tid: (route, stop_times) for tid, route, stop_times in data["trips"]}
    for route, trip_id, frm, dep, to, arr in rides:
        if trip_id not in trips:
            problems.append(f"unknown trip {trip_id}")
            continue
        real_route, stop_times = trips[trip_id]
        if real_route != route:
            problems.append(f"trip {trip_id} is on route {real_route}, not {route}")
        found = any(
            stop_times[p][0] == frm and stop_times[p][1] == seconds_of(dep)
            and stop_times[q][0] == to and stop_times[q][1] == seconds_of(arr)
            for p in range(len(stop_times)) for q in range(p + 1, len(stop_times))
        )
        if not found:
            problems.append(f"ride {trip_id} {frm}->{to} does not match its timetable")
    for previous, following, change in zip(rides, rides[1:], changes):
        if change != previous[4] or following[2] != previous[4]:
            problems.append("change stop does not match the rides")
        if following[1] == previous[1]:
            problems.append("same trip listed twice in a row")
        gap = seconds_of(following[3]) - seconds_of(previous[5])
        if gap < min_transfer_minutes * 60:
            problems.append(f"change at {change} takes {gap} s, less than the minimum")
    return problems


def run_cli(args, cwd=ROOT):
    return subprocess.run(
        [sys.executable, "-m", "busplanner", *args],
        cwd=cwd, capture_output=True, text=True, timeout=120,
    )


def write_temp(text, name="network.txt"):
    directory = tempfile.mkdtemp()
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def rng_for(seed):
    return random.Random(seed)
