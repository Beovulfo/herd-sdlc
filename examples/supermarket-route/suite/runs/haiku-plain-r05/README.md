# Supermarket route optimiser

Plans the walk of a "delivery guy" through any supermarket layout to prepare a
customer's basket, and simulates it step by step, measuring:

- **time-to-prepare-basket**: elapsed time from entrance until the basket reaches the checkout
- **distance-covered**: metres walked

It compares the optimised route against the **list-order** route (products
visited in the order the customer wrote them). Standard library only, Python 3.10+.

## How it works

1. **Map**: a grid of cells. `#` is a shelf, wall or fixture; `.` is aisle;
   `E` is the entrance; `C` is the checkout. Any shape works (L-shaped, islands,
   pillars, multiple cross-aisles). Each product has an ID, a short name and a
   cell (x, y) on the map. If the product's cell is a shelf, its pick point is
   the first walkable orthogonal neighbour.
2. **Walking model**: 8-connected Dijkstra with no corner cutting past shelves.
   Diagonal steps cost √2 cells. Cell size is set per map (e.g. 0.5 m or 1 m).
3. **Visit order**: an open path from entrance through all pick points to the
   checkout.
   - ≤ 10 products: Held-Karp dynamic programming, provably optimal.
   - more: cheapest insertion and nearest neighbour, each polished with 2-opt and
     Or-opt; the best result is kept.
   - The optimised plan is never worse than list order (it falls back to list order if needed).
4. **Simulation**: replays the route cell by cell and emits events (`move`,
   `pick`, `ready`) with running KPIs. Time = walking distance / walk speed
   plus a fixed pick time per product (defaults: 1.2 m/s, 4 s per product). These are
   assumptions to calibrate against real picking data.

## Usage

```bash
# Step-by-step simulation of both routes, with KPIs and a summary
python3 -m supermarket_route compare --map examples/demo_store.json --order examples/demo_order.json --verbose

# Replay in (scaled) real time: 20x faster than walking speed
python3 -m supermarket_route compare --map examples/demo_store.json --order examples/demo_order.json --realtime --speed 20

# Generate a random large store plus a basket
python3 -m supermarket_route random-store --seed 7 --width 120 --height 90 --cell 1.0 \
        --out big.json --order-out big_order.json --items 25
python3 -m supermarket_route compare --map big.json --order big_order.json

# Benchmark over many random stores (small / medium / very large)
python3 -m supermarket_route benchmark --scenarios 20

# Tests
python3 -m unittest discover -s tests
```

Map format (JSON):

```json
{ "name": "...", "cell_size_m": 1.0,
  "layout": ["E.........C", ".###..####.", "..........."],
  "products": [{"id": "P001", "name": "Milk 1L", "x": 1, "y": 1}] }
```

Order format: a JSON list of `"id:short name"` strings (or `{"id": ...}` objects).

## Results

The demo store (20×12 m) with a 6-item basket:

```
                 time-to-prepare      distance
list-order              115.0 s      109.1 m
optimized                69.3 s       54.4 m
saving                    39.7 %        50.1 %
Target: >= 30% time saving -> PASS
```

Benchmark of random stores (`benchmark --scenarios 12`, seed 2026, 8–40 items):

```
time-to-prepare saving: mean 57.0%  median 57.1%  min 49.0%  max 65.4%
distance saving:        mean 66.5%  median 67.3%
scenarios with >= 30% time saving: 12/12
```

Very large store (200×150 m at 1 m/cell, 2,648 products, 40 items): 3687 s → 1148 s
(68.9% saving), planned in about 2 s.

**Caveat on the baseline.** The benchmark's list-order baseline is a *random*
ordering of the basket. Savings against a customer list that was already sorted
by aisle would be smaller. This has not been measured here. Measure against the
real list-order behaviour of your customers before quoting the 30% figure.

## Limitations and next steps

- Walking speed and pick time are fixed parameters, not measured. The time saving
  is diluted by the fixed pick time (4 s/item by default).
- No aisle-direction or one-way constraints, no fragile-item or heavy-item
  ordering, no multiple baskets or multiple walkers.
- Products placed on the map must have a walkable neighbour; unreachable
  products raise an error.
- Visit order for more than 10 items is heuristic (near-optimal in tests, not proven).
