# basket_router — in-store route optimiser for the delivery picker

Plans and simulates the walk of a "delivery guy" who collects a customer's basket
in a supermarket, and compares two routes:

* **list-order** (baseline): items picked in the order the customer wrote them.
* **optimised**: the shortest open walk from the entrance, through every item, to the
  checkout/packing point.

It reports, step by step, the two KPIs:

* **time-to-prepare-basket** — simulated seconds from entrance until the basket is ready
  at the checkout (walking + picking).
* **distance-covered** — metres walked.

Standard library only, no external dependencies. Tested on Python 3.13.

## Inputs

**Store map** (JSON). The floor is a grid of `cell_size_m` squares; the layout is a list
of equal-length text rows:

```json
{
  "name": "my-store",
  "cell_size_m": 0.5,
  "layout": [
    "##########",
    "#E.......#",
    "#.##.##..#",
    "#........K"
  ],
  "products": [
    {"id": "P00001", "short_name": "Milk 1L", "x": 3, "y": 2}
  ]
}
```

* `#` blocked (walls, shelving, fixtures, pillars). Any other character is a walkable aisle.
* `E` entrance (start), `K` checkout/packing point (end). Optional `"entrance": [x, y]`
  and `"checkout": [x, y]` override them.
* `products[].x/y` is the cell of the product on the shelf (column, row). The picker
  stands on a walkable 4-neighbour of that cell.

Any shape works: rectangular halls, L-shapes, islands, pillars, dead ends. Only walkable
cells matter; unreachable products are reported as errors.

**Shopping list** (text, one product per line, `id:short name`; `#` starts a comment):

```
P02620:Bio Apples 330ml
P00457:Alpha Milk 6-pack
```

A `.json` list (strings or `{"id", "short_name"}` objects) is also accepted.

## Usage

```bash
# 1. Generate a big synthetic supermarket (240x160 cells = 120 m x 80 m, 3000 products)
python3 -m basket_router generate --width 240 --height 160 --products 3000 --pillars 60 \
        --seed 1 --out examples/big_store.json

# 2. Step-by-step simulation of one basket, both routes, live KPIs
python3 -m basket_router route --map examples/big_store.json --list examples/basket.txt \
        --trace examples/trace.json
#    add --realtime 60 to watch it at 60x real time, --quiet to hide per-pick lines

# 3. Benchmark over random baskets
python3 -m basket_router benchmark --map examples/big_store.json --baskets 50 \
        --min-items 10 --max-items 40 --seed 7 --csv examples/benchmark_results.csv

# Tests
python3 -m unittest discover -s tests
```

Model parameters (all CLI flags): `--walk-speed` (default 1.2 m/s), `--pick-time`
(default 4 s per item), `--ils-iterations` (optimiser effort), `--target` (30 %).

## How it works

1. **Walking distances** (`store.py`): A* on an 8-connected grid with octile heuristic.
   Diagonal steps are only allowed when both orthogonal neighbours are walkable, so the
   walker cannot cut through shelf corners. Distances are cached per cell pair.
2. **Distance matrix** (`planner.py`): entrance, every product's access cell, and checkout.
3. **Ordering** (`optimizer.py`), an open-path travelling-salesman problem with fixed
   start and end:
   * up to 10 items: Held-Karp dynamic programming, provably optimal;
   * more: nearest-neighbour construction, 2-opt and Or-opt (segments of 1–3 items, both
     orientations) local search, then iterated local search with segment-swap kicks.
     Deterministic for a given seed.
4. **Simulation** (`simulator.py`): walks the planned cell paths one cell at a time,
   advancing the clock by `step length / walk speed`, adding `pick time` at each item, and
   emitting a KPI snapshot per step and per pick. `--realtime` sleeps to animate it.
   A test checks that the simulated distance equals the planned route length.

## Results (measured, not estimated)

Store: 240 x 160 cells at 0.5 m (120 m x 80 m), 3000 products, 60 pillars, seed 1.
Walk 1.2 m/s, pick 4 s per item. Commands above were run as written.

**Single basket** (20 items, `examples/basket.txt`):

| KPI | list-order | optimised | saving |
|---|---|---|---|
| time-to-prepare-basket | 1116.5 s (18:37) | 464.6 s (07:45) | **58.4 %** |
| distance-covered | 1243.8 m | 461.5 m | 62.9 % |

**Benchmark** (50 random baskets, 10–40 items, seed 7):

| Comparison | mean | median | min | max | baskets ≥ 30 % |
|---|---|---|---|---|---|
| vs list-order (baseline asked for) | 59.4 % | 63.0 % | 37.6 % | 70.6 % | **50 / 50** |
| vs list sorted by shelf position (stronger baseline) | 45.1 % | — | 27.5 % | — | **49 / 50** |

Per-basket numbers: `examples/benchmark_results.csv`.

**Larger store** (400 x 300 cells = 200 m x 150 m, 8000 products, 400 pillars), 1 basket each:
65.3 % saving with 20 items, 72.7 % with 40 items.

### How to read these numbers

* The **list-order** baseline is a random permutation in the benchmark. That is the
  realistic case for a list written by a customer, and it is where the >30 % target is
  met by a wide margin.
* Against a **stronger baseline** (a person who sorts the list by shelf position), the
  saving is smaller: mean 45 %, and one basket of 50 falls just under 30 % (27.5 %). So
  "more than 30 %" holds in the aggregate, but not on every basket against that baseline.
* Savings are on **walking + picking** time with a fixed 4 s/pick. Picking time is the same
  for both routes, so it dilutes the saving; a slower walker or a faster picker would change
  the percentages.
* These are **simulated** results on a **synthetic** store, with assumed walk and pick
  speeds. Real stores need the real map, measured speeds, and real queue and checkout
  effects, which this model does not include.

## Assumptions and limitations

* Products are picked from **one** access cell (the first walkable neighbour in N, E, S, W
  order). Choosing among several access cells per shelf could shorten routes further.
* Distances are grid-based and 8-connected. Grid resolution (`cell_size_m`) limits precision;
  0.5 m is a reasonable default for shelf-level movement.
* Planning cost grows with the number of items squared (one A* per pair of points, cached).
  Measured: about 6 s for 20 items and 25 s for 40 items on the 400 x 300 store. That is
  fine for planning a basket before the picker moves, but a live re-planning loop would need
  a precomputed distance table per store or a coarser grid.
* Walk speed, pick time, and the time at the checkout are fixed parameters, not measured.
* The optimiser is a heuristic beyond 10 items, so it is not guaranteed optimal there.
  It returns valid, deterministic routes, and at 10 items and below it is exact.
* Crowding, aisle blockages, trolleys, and fridge or freezer trips are not modelled.

## Files

```
basket_router/
  store.py       map model, A* walking distance, shopping-list parsing
  optimizer.py   open-path TSP: Held-Karp (exact, n <= 10) + local search + ILS
  planner.py     distance matrix, list-order / aisle-sorted / optimised routes
  simulator.py   step-by-step simulation with KPI events and optional real-time pacing
  benchmark.py   random-basket comparison and summary statistics
  generator.py   synthetic big-box supermarket generator
  __main__.py    CLI: generate | route | benchmark
tests/test_basket_router.py   20 unit tests
examples/      generated map, example basket, step trace, benchmark CSV
```
