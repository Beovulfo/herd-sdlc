"""Write a synthetic GTFS feed of any size, for testing and benchmarking.

    python3 tools/make_synthetic_feed.py OUT_DIR --stops 10000 --routes 1500 \
        --trips-per-route 30 --stops-per-route 25

Stops are scattered on a square; each route is a random walk of nearby stops,
and its buses run every so often through the service day.  Transfers link
nearby stops on foot.  Not a realistic city, but the right size and shape.
"""

import argparse
import math
import os
import random


def hms(seconds):
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--stops", type=int, default=10000)
    ap.add_argument("--routes", type=int, default=1500)
    ap.add_argument("--trips-per-route", type=int, default=30)
    ap.add_argument("--stops-per-route", type=int, default=25)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    os.makedirs(args.out, exist_ok=True)

    side = math.ceil(math.sqrt(args.stops))
    coords = [(i % side, i // side) for i in range(args.stops)]
    coords = [(x + rng.random() * 0.5, y + rng.random() * 0.5) for x, y in coords]
    # Neighbours by grid cell, so routes and transfers stay local.
    grid = {}
    for i, (x, y) in enumerate(coords):
        grid.setdefault((int(x) // 4, int(y) // 4), []).append(i)

    def near(i):
        x, y = coords[i]
        cx, cy = int(x) // 4, int(y) // 4
        out = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                out.extend(grid.get((cx + dx, cy + dy), ()))
        return out

    with open(os.path.join(args.out, "stops.txt"), "w") as fh:
        fh.write("stop_id,stop_name,stop_lat,stop_lon\n")
        for i, (x, y) in enumerate(coords):
            fh.write(f"S{i},Stop {i},{50 + y * 0.001:.6f},{4 + x * 0.001:.6f}\n")

    routes_lines = ["route_id,route_short_name,route_type"]
    trips_lines = ["route_id,service_id,trip_id"]
    st_lines = ["trip_id,arrival_time,departure_time,stop_id,stop_sequence"]
    for r in range(args.routes):
        # Random walk over nearby stops.
        cur = rng.randrange(args.stops)
        seq = [cur]
        while len(seq) < args.stops_per_route:
            cand = [c for c in near(cur) if c not in seq]
            if not cand:
                break
            cur = rng.choice(cand)
            seq.append(cur)
        if len(seq) < 2:
            continue
        routes_lines.append(f"R{r},{r},3")
        hop = [rng.randint(60, 240) for _ in range(len(seq) - 1)]
        first_offsets = sorted(rng.randint(5 * 3600, 23 * 3600) for _ in range(args.trips_per_route))
        for k, start in enumerate(first_offsets):
            tid = f"R{r}T{k}"
            trips_lines.append(f"R{r},WKD,{tid}")
            t = start
            for j, stop in enumerate(seq):
                if j > 0:
                    t += hop[j - 1]
                arr = t
                t += 20
                st_lines.append(f"{tid},{hms(arr)},{hms(t)},S{stop},{j + 1}")

    def write(name, lines):
        with open(os.path.join(args.out, name), "w") as fh:
            fh.write("\n".join(lines) + "\n")

    write("routes.txt", routes_lines)
    write("trips.txt", trips_lines)
    write("stop_times.txt", st_lines)
    write("calendar.txt", ["service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
                           "start_date,end_date", "WKD,1,1,1,1,1,0,0,20260101,20271231"])
    tr = ["from_stop_id,to_stop_id,transfer_type,min_transfer_time"]
    for i in range(args.stops):
        for j in rng.sample(near(i), min(3, len(near(i)))):
            if j != i:
                tr.append(f"S{i},S{j},2,{rng.randint(60, 240)}")
    write("transfers.txt", tr)
    print(f"wrote {args.out}: {args.stops} stops, {len(routes_lines) - 1} routes, "
          f"{len(trips_lines) - 1} trips, {len(st_lines) - 1} stop_times rows")


if __name__ == "__main__":
    main()
