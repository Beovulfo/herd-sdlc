"""Shared helpers for the planner tests: CLI runner, generators, brute-force oracle.

The oracle is written separately from planner.py on purpose. It relaxes labels
to a fixpoint and never reads planner code.
"""
import importlib.util
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANNER = os.path.join(ROOT, "planner.py")
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
INF = float("inf")
SHAPES = ["line", "grid", "star", "loops", "disconnected", "degenerate", "midnight"]


def load_planner():
    spec = importlib.util.spec_from_file_location("planner_under_test", PLANNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_cli(args, cwd=ROOT):
    return subprocess.run([sys.executable, PLANNER, *args], capture_output=True,
                          text=True, cwd=cwd, timeout=120)


def cli_on(raw, args, json_out=False):
    """Write the network dict to a temp file and run the CLI on it."""
    folder = tempfile.mkdtemp(prefix="planner-test-")
    try:
        path = os.path.join(folder, "network.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(raw, handle)
        extra = ["--json"] if json_out else []
        return run_cli([path, *args, *extra])
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def hms(text):
    """Seconds from H:MM, HH:MM or HH:MM:SS (test-side parser)."""
    parts = [int(p) for p in text.split(":")]
    while len(parts) < 3:
        parts.append(0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def oracle(raw, start, dest, dep, min_change):
    """Earliest arrival in seconds at dest, or None. Fixpoint label relaxation.

    ready[s] is the earliest time one can wait at s and board (dep at start,
    arrival + min_change elsewhere). A trip is boarded at its first catchable
    stop and then ridden to its end for free.
    """
    if start == dest:
        return dep
    seqs = []
    for route in raw["routes"]:
        for trip in route["trips"]:
            seqs.append([(stop, hms(t)) for stop, t in zip(route["stops"], trip["times"]) if t is not None])
    ready = {start: dep}
    best = INF
    changed = True
    while changed:
        changed = False
        for seq in seqs:
            first = None
            for p, (stop, t) in enumerate(seq):
                if stop in ready and ready[stop] <= t:
                    first = p
                    break
            if first is None:
                continue
            for stop, t in seq[first + 1:]:
                if t + min_change < ready.get(stop, INF):
                    ready[stop] = t + min_change
                    changed = True
                if stop == dest and t < best:
                    best = t
                    changed = True
    return None if best == INF else best


def fmt_gen(seconds, rng):
    """Random but valid time spelling for a generated time."""
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    head = f"{hours:02d}" if rng.random() < 0.5 else f"{hours}"
    text = f"{head}:{minutes:02d}"
    if secs or rng.random() < 0.1:
        text += f":{secs:02d}"
    return text


def _trip_times(rng, length, t0, skip_p):
    times, t = [], t0
    for i in range(length):
        if i:
            t += rng.choice([0, 60, 120, 180, 240, 300, 420, 540, 900, 1200]) + rng.randint(0, 30)
        keep = i == 0 or i == length - 1 or rng.random() >= skip_p
        times.append(t if keep else None)
    return times


def gen_network(rng, shape, size=None):
    """A random network of one of the shapes, as the JSON dict the spec describes."""
    n = size or rng.randint(3, 9)
    stops = [f"S{i}" for i in range(n)]
    seqs = []
    if shape == "line":
        seqs.append(list(stops))
    elif shape == "grid":
        w = max(2, int(n ** 0.5))
        rows = [stops[i:i + w] for i in range(0, n, w)]
        seqs.extend(r for r in rows if len(r) > 1)
        for c in range(w):
            col = [r[c] for r in rows if len(r) > c]
            if len(col) > 1:
                seqs.append(col)
    elif shape == "star":
        for s in stops[1:]:
            seqs.append([stops[0], s])
            seqs.append([s, stops[0]])
    elif shape == "loops":
        seqs.append([stops[0], stops[1], stops[2 % n], stops[0]])
        seqs.append(list(reversed(stops)) + [stops[-1]])
    elif shape == "disconnected":
        half = max(1, n // 2)
        seqs.append(stops[:half])
        seqs.append(stops[half:] or [stops[0]])
    elif shape == "degenerate":
        seqs.append([stops[0]])
        seqs.append([stops[-1], stops[-1]])
    elif shape == "midnight":
        seqs.append(list(stops))
        seqs.append(list(reversed(stops)))
    routes = []
    for r, seq in enumerate(seqs):
        trips = []
        if shape == "degenerate" and r % 2 == 0:
            trips = []  # route with no trips
        else:
            base = rng.randint(23 * 3600, 25 * 3600) if shape == "midnight" else rng.randint(6 * 3600, 9 * 3600)
            for k in range(rng.randint(1, 3)):
                t0 = base + k * rng.randint(300, 1800)
                times = _trip_times(rng, len(seq), t0, 0.25 if shape != "line" else 0.0)
                trips.append({"id": f"t{k}", "times": [None if v is None else fmt_gen(v, rng) for v in times]})
        routes.append({"id": f"R{r}", "stops": seq, "trips": trips})
    return {"stops": [{"id": s, "name": f"Name {s}"} for s in stops], "routes": routes}


def random_queries(rng, raw, count):
    ids = [s["id"] for s in raw["stops"]]
    out = []
    for _ in range(count):
        if not ids:
            break
        start = rng.choice(ids)
        dest = rng.choice(ids)
        dep = rng.randint(5 * 3600, 26 * 3600)
        mc = rng.choice([180, 180, 240, 300])
        out.append((start, dest, dep, mc))
    return out


def gen_scale(rng, stops=5000, routes=600, trips=60, per_route=20):
    """The C2 scale network: many stops, routes and trips."""
    names = [f"P{i}" for i in range(stops)]
    out_routes = []
    for r in range(routes):
        seq = [rng.choice(names) for _ in range(per_route)]
        trip_list = []
        for k in range(trips):
            t = rng.randint(5 * 3600, 22 * 3600)
            times = []
            for i in range(per_route):
                times.append(f"{t // 3600:02d}:{(t % 3600) // 60:02d}")
                t += rng.randint(60, 240)
            trip_list.append({"id": f"t{k}", "times": times})
        out_routes.append({"id": f"R{r}", "stops": seq, "trips": trip_list})
    return {"stops": [{"id": n, "name": f"Stop {n}"} for n in names], "routes": out_routes}
