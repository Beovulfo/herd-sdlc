# routeopt: picking route optimizer

Finds a short route for a picker who collects a shopping list in a supermarket, and simulates
the walk step by step with two KPIs: time-to-prepare-basket (seconds) and distance-covered (cells).
It compares the optimized route with the list-order route.

Standard library only (Python 3).

## Input

Map file: grid lines, then a line `---`, then one product per line.

```
#########
#S......#
#########
---
A1:apple:0,2
B7:bread:0,6
C3:cheese:2,4
```

- `#` blocked, `.` walkable, `S` start and checkout (exactly one).
- Product `ID:short name:row,col`, 0-based. A product on a `#` cell is picked from the first
  walkable neighbour (up, down, left, right) that the start can reach.

List file: one `id:short name` per line, or all on one line separated by commas.
Each entry must match a product in the map. A repeated ID is picked twice.

## Run

```
python3 -m routeopt MAP LIST                 # one JSON line per step, then the summary
python3 -m routeopt MAP LIST --summary       # only the summary
python3 -m routeopt MAP LIST --pick-seconds 5 --step-seconds 1
```

Summary lines:

```
list-order: distance=14 time=29.0
optimized: distance=10 time=25.0
saving: 13.8%
```

Each step line: `{"route", "event": start|move|pick|end, "step", "distance", "time_s", "position"}`.

Refusals (unknown ID, unreachable requested product, contradictory map, bad file) print one
`routeopt: error:` line to stderr and exit 2.

## Demo: 30% saving on a seeded multi-aisle store

```
python3 -m routeopt.gen demo --seed 1
python3 -m routeopt demo/map.txt demo/list.txt
```

Seed 1 gives `saving: 60.8%` (list-order 400 steps, optimized 96 steps).
The 30% claim is checked on seeds 1 to 20 (`tests/test_saving.py`), not on every layout.

## Method

- Distances: breadth-first search over walkable cells, so any layout works (open, maze,
  multi-aisle, obstacles, disconnected parts).
- Up to 8 picks: exact best order (Held-Karp). More: nearest neighbour plus 2-opt.
  The result is never longer than the list order.

## Tests

```
python3 -m unittest discover -s tests -t . -p 'test_*.py'
```
