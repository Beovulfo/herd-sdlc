# routeopt: picking-route optimizer for supermarkets

Plans the walk of a picker who collects a customer's basket, and simulates it step by step with
two KPIs: `time_to_prepare_basket` and `distance_covered`. It compares the optimized route with the
list-order route. Standard library only (Python 3).

## Inputs

**Map** (JSON):

```json
{"grid": ["#######", "#.....#", "#######"],
 "start": [1, 1],
 "products": [{"id": "A", "name": "apples", "pos": [0, 5]}]}
```

- `grid`: rows of `#` (blocked, shelf or wall) and `.` (walkable). All rows have equal length.
- `start`: `[row, col]` of the packing station, walkable. The picker starts and ends there.
- `products`: `id`, short `name`, `pos` `[row, col]`. A product on a blocked cell is picked from an
  adjacent walkable cell. A product on a walkable cell is picked from that cell.
  The same `id` may not appear with different data.

**List** (text): `id:short name` entries, one per line or comma separated. The `:name` part is
optional. A name that differs from the map only in case or surrounding spaces is accepted.

## Commands

```
python3 -m routeopt compare  --map MAP.json --list LIST.txt [--min-saving 30]
python3 -m routeopt simulate --map MAP.json --list LIST.txt [--strategy optimized|list-order] [--delay 0.2]
```

`compare` prints:

```
optimized distance=8 time=23
list-order distance=10 time=25
saving=8.0%
```

With `--min-saving N` it exits 1 unless the saving is more than N percent.

`simulate` prints one line per step (a move to a neighbouring cell, or a product pick), each with the
running `time` and `distance`, then the KPI line:

```
step 1: move to (1,2) time=1 distance=1
step 2: pick C cheese at (1,2) time=6 distance=1
...
KPI time_to_prepare_basket=23 distance_covered=8
```

`--step-seconds` (default 1) and `--pick-seconds` (default 5) set the time model.

Refusals (unknown product id, product unreachable from the start, malformed input) print one
`error:` line on stderr and exit 2.

## Algorithm

- Up to 10 products: exact. Held-Karp over products and their access cells.
- Above 10 products: nearest-neighbour plus 2-opt, using one access cell per product (the one
  nearest the start). The list order is also tried as a starting point.
- Distances are shortest walks on the grid (breadth-first search). Only the needed cells are searched,
  so large maps work.

## Tests

```
python3 -m unittest discover -s tests -t .
```

The tests include generated layouts (open halls, aisles, mazes, random obstacles, disconnected
maps, 1xN corridors), a 500x500 map with 20 products, brute-force checks of optimality on small
inputs, and independent recounts of every KPI from the printed trace.

## Limits

- The 30% saving is measured on the fixed benchmark `benchmarks/demo_map.json` (41x25, 60 products)
  with `benchmarks/demo_list.txt` (25 items, random order). It is not a claim for every store or list.
  Short lists on small maps can save less.
- The time model is constant: 1 s per move, 5 s per pick. No congestion, no multiple pickers.
- Optimality is proven by brute force only up to 7 products in the tests. The exact search runs up to 10.
