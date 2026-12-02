# routeopt: supermarket picking route optimizer

Plans the walk of a picker who collects a customer's list in one supermarket map,
and compares it with the route that visits the items in list order.

## Use

    python3 -m routeopt summary  MAP [--list LIST]        # list-order vs optimized, and the saving
    python3 -m routeopt simulate MAP [--list LIST] --route list|optimized   # one line per step
    python3 -m routeopt benchmark [--check]               # fixed 30-scenario set

Map file: `[grid]` (`#` shelf, `.` floor, one `S` start/checkout), `[products]`
(`id:short name @ row,col`), optional `[list]` (`id:short name` per line, or comma-separated, or ids only).
See `tests/data/corridor.map` for an example.

## Model

- Walking distance is the shortest path around shelves, 1 m per cell, 1.0 m/s.
- Each pick takes 5 s. Time = distance / speed + picks x pick time.
- The route starts and ends at `S`.
- The optimized route is nearest-neighbour plus 2-opt and or-opt. It is never longer than list order.
- Shelf products are picked from their first reachable floor neighbour (up, left, down, right).

## Tests

    python3 -m unittest discover -s tests -t . -p 'test_*.py'

## Limits

The saving is a measured result on the benchmark scenario set, not a guarantee.
Real store maps, one-way aisles, and several pickers are not modelled.
