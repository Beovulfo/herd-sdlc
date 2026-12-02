# routeopt — supermarket basket route optimizer

Plans the walk of a delivery picker through any supermarket layout, simulates it
step by step, and reports two live KPIs against the list-order route:

- **time-to-prepare-basket** — seconds from leaving the entrance until the basket is
  complete and the picker reaches the checkout (walking + picking time).
- **distance-covered** — metres walked.

Standard library only (Python 3.9+). No install step.

## Quick start

```bash
# 1. Generate a synthetic supermarket (or use your own map, see "Input formats")
python3 -m routeopt generate --seed 7 --out examples/store_medium.json

# 2. Plan + simulate one shopping list, both routes, live KPIs
python3 -m routeopt run --store examples/store_medium.json \
        --list examples/shopping_list_sample.txt --trace trace.json

# Watch it at 60x real time (one simulated minute per real second)
python3 -m routeopt run --store examples/store_medium.json \
        --list examples/shopping_list_sample.txt --realtime 60

# 3. Benchmark on many random stores and lists
python3 -m routeopt bench --stores 30 --items 10 20 30 40 --pick-times 0 3 6 10

# Tests
python3 -m unittest tests.test_routeopt -v
```

Options for `run`: `--walk-speed` (m/s, default 1.2), `--pick-time` (s per item,
default 6.0), `--realtime N` (pace at N× real time), `--trace FILE` (full
event-by-event JSON), `--quiet`.

## Input formats

**Store map (JSON)**

```json
{
  "name": "my-store",
  "cell_size_m": 0.5,
  "layout": [
    "##########",
    "#S.......#",
    "#.#####..#",
    "#........C",
    "##########"
  ],
  "products": [
    {"id": "P0001", "name": "Milk 1L", "row": 2, "col": 2}
  ]
}
```

- `layout`: one string per grid row. `#` is blocked (shelf, fixture, wall, pillar);
  any other character is walkable. `S` marks the entrance and `C` the checkout.
  Either can also be given explicitly as `"entrance": [r, c]` / `"checkout": [r, c]`.
- `products[].row/col`: the fixture cell holding the product. A product can be picked
  from any walkable cell touching its fixture.
- Any layout works: aisles, islands, pillars, open floor. Sealed-off areas are fine;
  products the entrance cannot reach are rejected with a clear error.

**Shopping list (text)**: one `id:short name` per line. The id is what is matched;
the short name is informational. `#` starts a comment. The order in the file is the
customer's order, used as the baseline.

```
P0152:Olive Oil
P0190:Tomatoes
```

## How it works

**Walking model.** The map is a grid, 8-connected, octile costs (1 for straight,
√2 for diagonal), no corner cutting through blocked cells. Shortest paths use A*.

**Planning** (`routeopt/planner.py`) is a Generalised TSP: visit one access cell per
product, start at the entrance, end at the checkout, minimise walking distance.

1. A distance oracle computes exact walking distances between the candidate access
   cells of the requested items only (one Dijkstra per cell). Store size does not
   change the number of searches.
2. The pick order comes from a tour heuristic on a product-to-product matrix:
   nearest-neighbour, then 2-opt and or-opt until no improving move remains.
   That matrix uses the best access cell per pair, so it only approximates the walk.
3. The candidate orders are re-scored with the exact access-cell dynamic programme.
   The list order is always a candidate, so the optimized route is never longer than
   list order.
4. Lists of up to **7 items** are solved exactly by enumerating all orders. For longer
   lists, the heuristic is refined with exact-cost 2-opt and single-node moves.
   Optimality is not guaranteed above 7 items.

The list-order baseline uses the same access-cell DP and the same shortest paths.
The only difference is the order, so every saving comes from ordering.

**Simulation** (`routeopt/simulate.py`) moves the picker one grid cell at a time.
Each step takes `step_length / walk_speed`, each pick takes `pick_time`. After every
event it updates `time_to_prepare_s`, `distance_m`, items picked, and items remaining.
Because pick time is the same for every item, minimising distance also minimises
time. Walking distance does not depend on pick time, so the benchmark re-simulates
without re-planning when it varies pick time.

## Results

Benchmark: `python3 -m routeopt bench --stores 30 --items 10 20 30 40 --pick-times 0 3 6 10`
(30 random synthetic stores, 60×40 cells = 30×20 m, 200 products each, walk 1.2 m/s,
one random list per store). Each row is over 30 lists. Time saving = reduction in
time-to-prepare; distance saving is independent of pick time.

| items | pick s | time saving mean | median | p10 | min | distance saving mean | ≥30 % time saving |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 0 | 50.8 | 50.9 | 42.8 | 31.7 | 50.8 | 100 % |
| 10 | 3 | 42.9 | 43.1 | 35.2 | 25.4 | 50.8 | 93 % |
| 10 | 6 | 37.2 | 37.3 | 29.8 | 21.2 | 50.8 | 87 % |
| 10 | 10 | 31.6 | 31.7 | 24.8 | 17.3 | 50.8 | 70 % |
| 20 | 0 | 66.1 | 67.0 | 60.3 | 51.3 | 66.1 | 100 % |
| 20 | 3 | 55.3 | 56.6 | 48.6 | 41.7 | 66.1 | 100 % |
| 20 | 6 | 47.6 | 48.4 | 40.6 | 35.1 | 66.1 | 100 % |
| 20 | 10 | 40.2 | 40.9 | 33.4 | 29.1 | 66.1 | 97 % |
| 30 | 0 | 72.5 | 72.6 | 70.0 | 67.1 | 72.5 | 100 % |
| 30 | 3 | 60.5 | 60.7 | 56.7 | 53.9 | 72.5 | 100 % |
| 30 | 6 | 51.9 | 52.0 | 47.7 | 45.1 | 72.5 | 100 % |
| 30 | 10 | 43.6 | 43.9 | 39.4 | 37.0 | 72.5 | 100 % |
| 40 | 0 | 76.8 | 77.0 | 73.8 | 73.4 | 76.8 | 100 % |
| 40 | 3 | 63.9 | 64.3 | 60.0 | 59.7 | 76.8 | 100 % |
| 40 | 6 | 54.8 | 55.0 | 50.6 | 49.6 | 76.8 | 100 % |
| 40 | 10 | 46.0 | 46.5 | 41.9 | 40.5 | 76.8 | 100 % |

Planning time per list: about 0.1 s (10 items) to 0.9 s (40 items) on a 60×40 grid.
On a 200×150 grid with 800 products: about 8 s for 40 items and 19 s for 80 items.

**How to read this.** The baseline is a random order, a stand-in for a customer who
writes items down in no particular order. Against that baseline, the optimizer clears
30 % time saving in most cases, and in every 30- and 40-item case at pick times up
to 6 s. The 30 % threshold is not met everywhere: 10-item lists at 6 s pick time
fall below it in 13 % of stores. Saving falls as pick time rises, because a larger
fixed picking cost dilutes the walking saving.

**What these numbers do not show.** They come from synthetic maps and random
orders. Real stores have different layouts, and real customer orders are not random.
A list written in the order of the shelves the customer remembers will save less.
The 30 % target should be checked against your real maps and against the list order
your pickers actually follow today, using the same `run` and `bench` commands.

## Assumptions to check

- Walk speed 1.2 m/s and pick time 6 s per item are defaults, not measurements.
  Calibrate both on your store before quoting time figures.
- Access is from a walkable cell touching the fixture, with no reach or height limit.
- Trolley width and one-way aisles are not modelled. The grid is 0.5 m by default.
- Pick time is constant per item. Items per trip are not capped.

## Scaling notes

- Planning cost depends on the number of requested items, not on store size. Store size
  matters only for the Dijkstra and A* searches, which stop early.
- Tested up to 80 items per list on an 800-product, 200×150 grid. Larger lists are
  untested. For very large maps or lists, the next step would be a waypoint or
  aisle-graph reduction and a compiled distance matrix (for example scipy's `csgraph`).

## Files

| file | purpose |
|---|---|
| `routeopt/store.py` | map model, A* / Dijkstra, list parsing |
| `routeopt/planner.py` | access-cell DP, tour heuristic, exact refinement, `plan_routes` |
| `routeopt/simulate.py` | step-by-step simulator and KPIs |
| `routeopt/generate.py` | synthetic supermarket generator |
| `routeopt/benchmark.py` | optimized vs list-order benchmark |
| `routeopt/cli.py` | `generate`, `run`, `bench` commands |
| `tests/test_routeopt.py` | unit tests (store, planner, simulator) |
| `examples/` | sample store map and shopping list |
