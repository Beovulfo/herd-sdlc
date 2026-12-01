"""Shared helpers for the planner tests: CLI runner, random networks, two independent oracles."""

import heapq
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import planner  # noqa: E402

PLANNER = os.path.join(ROOT, "planner.py")
SHAPES = ("line", "star", "grid", "sparse", "disconnected")


def write_text(text):
    fd, path = tempfile.mkstemp(suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def run_cli(network_path, origin, dest, depart, min_change=None):
    cmd = [sys.executable, PLANNER, network_path, "--from", origin, "--to", dest, "--depart", depart]
    if min_change is not None:
        cmd += ["--min-change", str(min_change)]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)


def run_cli_text(text, origin, dest, depart, min_change=None):
    path = write_text(text)
    try:
        return run_cli(path, origin, dest, depart, min_change)
    finally:
        os.unlink(path)


def fmt_minutes(minutes):
    return f"{minutes // 60}:{minutes % 60:02d}"


def random_network_text(rng, shape):
    """A small random network in the text format. Times may pass midnight."""
    n = rng.randint(4, 6)
    ids = [f"S{i}" for i in range(n)]
    lines = [f"stop {ids[i]} Stop {chr(65 + i)}" for i in range(n)]
    if shape == "disconnected":
        half = n // 2
        groups = [list(range(0, half)), list(range(half, n))]
    else:
        groups = [list(range(n))]
    for t in range(rng.randint(1, 8)):
        group = rng.choice(groups)
        k = rng.randint(2, min(4, len(group)))
        if shape == "line":
            start = rng.randrange(len(group) - k + 1)
            seq = group[start:start + k]
        elif shape == "star":
            seq = rng.sample(group, k)
            if group[0] not in seq:
                seq[0] = group[0]
        elif shape == "grid":
            pos = rng.choice(group)
            seq = [pos]
            while len(seq) < k:
                step = rng.choice([-2, -1, 1, 2])
                if 0 <= pos + step < n:
                    pos += step
                seq.append(pos)
        else:  # sparse and disconnected
            seq = rng.sample(group, k)
        start_min = rng.choice([rng.randint(420, 540), rng.randint(1380, 1500)])
        cur = start_min
        tokens = []
        for stop in seq:
            arr = cur
            dep = arr + rng.choice([0, 0, 1, 2])
            if rng.random() < 0.5 or dep == arr:
                tok = fmt_minutes(arr)
            else:
                tok = f"{fmt_minutes(arr)}/{fmt_minutes(dep)}"
            tokens.append(f"{ids[stop]}@{tok}")
            cur = dep + rng.randint(1, 15)
        lines.append(f"trip R{t} " + " ".join(tokens))
    return "\n".join(lines) + "\n"


def random_query(rng, net):
    stops = len(net.stop_ids)
    origin = rng.randrange(stops)
    dest = rng.randrange(stops)
    depart = rng.randint(420, 1500) * 60
    min_change = rng.choice([0, 60, 120, 180, 300])
    return origin, dest, depart, min_change


def oracle_dijkstra(net, origin, dest, depart, min_change):
    """Independent oracle: Dijkstra over bus positions (on bus, arrived / departing).

    Returns the earliest arrival at dest in seconds, or None.
    """
    trips = net.trips
    heap = []
    counter = 0
    for t, (_, stops, _, deps) in enumerate(trips):
        for i, s in enumerate(stops):
            if s == origin and deps[i] >= depart:
                heapq.heappush(heap, (deps[i], counter, ("dep", t, i)))
                counter += 1
    done = set()
    while heap:
        when, _, state = heapq.heappop(heap)
        if state in done:
            continue
        done.add(state)
        kind, t, i = state
        _, stops, arrs, deps = trips[t]
        if kind == "dep":
            if i + 1 < len(stops):
                heapq.heappush(heap, (arrs[i + 1], counter, ("arr", t, i + 1)))
                counter += 1
        else:
            if stops[i] == dest:
                return when
            heapq.heappush(heap, (deps[i], counter, ("dep", t, i)))  # stay on the bus
            counter += 1
            here = stops[i]
            for u, (_, stops_u, _, deps_u) in enumerate(trips):
                if u == t:
                    continue
                for j, s in enumerate(stops_u):
                    if s == here and deps_u[j] >= when + min_change:
                        heapq.heappush(heap, (deps_u[j], counter, ("dep", u, j)))
                        counter += 1
    return None


def relaxation_earliest(net, origin, dest, depart, min_change):
    """Second, simpler oracle: repeat relaxation over all trips until nothing changes.

    Returns the earliest arrival at dest in seconds, or None when unreachable.
    """
    INF = float("inf")
    ready = [INF] * len(net.stop_ids)   # earliest time a bus can be boarded at a stop
    arrival = [INF] * len(net.stop_ids)
    ready[origin] = depart
    changed = True
    while changed:
        changed = False
        for _, stops, arrs, deps in net.trips:
            for i, s in enumerate(stops):
                if ready[s] <= deps[i]:
                    for k in range(i + 1, len(stops)):
                        sk = stops[k]
                        if arrs[k] < arrival[sk]:
                            arrival[sk] = arrs[k]
                            changed = True
                        if arrs[k] + min_change < ready[sk]:
                            ready[sk] = arrs[k] + min_change
                            changed = True
                    break  # riding from the first boardable stop covers the rest
    value = arrival[dest]
    if dest == origin:
        return depart
    return None if value == INF else value


def parse_output(lines):
    """Read the printed journey with its own parser (not the planner's)."""
    import re
    arrive = re.fullmatch(r"Arrive (\S+) at (\d+:\d{2}(?::\d{2})?)", lines[0])
    takes, changes = [], []
    for line in lines[1:]:
        m = re.fullmatch(r"Take (\S+) from (\S+) at (\S+) to (\S+) at (\S+)", line)
        if m:
            takes.append(m.groups())
            continue
        m = re.fullmatch(r"Change at (\S+)", line)
        if m:
            changes.append(m.group(1))
            continue
        raise AssertionError(f"unexpected output line: {line!r}")
    return arrive.groups() if arrive else None, takes, changes


def clock(text):
    parts = [int(p) for p in text.split(":")]
    while len(parts) < 3:
        parts.append(0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]
