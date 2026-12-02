# routeopt: picking route for the delivery guy

Finds the shortest walk through any supermarket map that visits every product on a
customer's list, and compares it with the walk in list order. Standard library only
(Python 3).

## Input

One text file with three sections:

```
MAP
#######
S.....E
#######
PRODUCTS
1:milk:1:4
2:bread:1:1
3:eggs:1:5
LIST
1:milk
2:bread
3:eggs
```

- `MAP`: one row per line. `#` wall or shelf, `.` floor, `S` start, `E` checkout. Exactly one `S` and one `E`. All rows the same width.
- `PRODUCTS`: `id:short-name:row:col`, 0-based. A header line is optional. A product on a `#` cell is picked from a floor cell next to it.
- `LIST`: the customer's products in their order, `id` or `id:short-name`, one per line or comma-separated. `--list FILE` replaces the LIST section.

## Run

```
python3 -m routeopt store.txt
python3 -m routeopt store.txt --trace          # one line per step, both routes
python3 -m routeopt store.txt --trace --delay 0.05   # live view
```

Output:

```
order: 2 1 3
optimized: distance=6 time=21
baseline: distance=12 time=27
saving: time=22.2% distance=50.0%
```

## KPIs

- `time-to-prepare-basket` (seconds): 1 s per step, 5 s per pick, including the walk to `E`.
- `distance-covered` (steps): 4-neighbour steps from `S` to `E`.
- `saving`: (baseline - optimized) / baseline, for time and distance.

A trace line reads `t=<s> pos=<r>,<c> dist=<n> picked=<k>`. Each move and each pick is one line.

## Method

- Walking distances: breadth-first search on the grid, so any layout works (aisles, islands, blobs, serpentine). A requested product in a part of the store that `S` cannot reach is refused; unrequested ones are ignored.
- Up to 9 products: exact search (dynamic programming over subsets, pick cell chosen too).
- Above 9 products: nearest neighbour, then 2-opt, then the best pick cells for that order. This is a heuristic and not proven optimal.
- Baseline: the list order, with the same pick-cell rule.

## Refusals

Bad input ends with one line on stderr and exit code 1, never a traceback. Refused: missing or unreadable files, empty input, missing sections, ragged or unknown map characters, S or E not exactly one, malformed or out-of-map product lines, a product id given twice with different data, unknown or duplicate list ids, a list name that contradicts the map, a requested product with no reachable floor cell, and an unreachable checkout.

## Tests

```
python3 -m unittest discover -s tests -t . -p 'test_*.py'
```

`tests/support.py` holds the test's own reader, BFS and route maths; it does not import `routeopt`. `routeopt/generate.py` makes store files (families: aisles, islands, blobs, serpentine) for tests and demos.

## Known limits

- The 30% demonstration uses generated shelf-and-aisle stores with 40 random-order items (seeds 1 to 5, 120x80 and 300x200). Real stores, short lists, or lists already in near-optimal order may save less.
- Time model is fixed: 1 s per step, 5 s per pick. There are no moving shoppers, one-way aisles, or multiple floors.
- Above 9 products the route is a heuristic.
- Coordinates are 0-based `row:col`.
