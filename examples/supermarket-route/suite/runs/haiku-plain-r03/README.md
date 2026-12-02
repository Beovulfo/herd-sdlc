# Supermarket route optimizer

Plans and simulates the picking route of a "delivery guy" who collects a customer's
basket, and compares it with the route that follows the customer's list order.
Standard library only (Python 3.10+).

## Inputs

**Store map** (JSON): a character grid plus localised products.

```json
{
  "name": "my-store",
  "cell_size_m": 0.5,
  "grid": [
    "##########",
    "#E.......K",
    "#.#######.",
    "#.........",
    "##########"
  ],
  "products": [
    {"id": "P0001", "short_name": "Milk 1L", "x": 3, "y": 0},
    {"id": "P0002", "short_name": "Eggs 6 pack", "x": 6, "y": 2}
  ]
}
```

- Grid symbols: `#` blocked (wall, shelf, fixture), `.` aisle floor, `E` entrance, `K` checkout.
- `x` is the column and `y` the row (row 0 at the top).
- A product sits on its own cell (usually a shelf). The picker stands on the product's
  *access cell*: the cell itself if walkable, otherwise the first walkable neighbour
  (up, down, left, right). An explicit `"access": [x, y]` overrides this.
- Any layout works: L-shapes, islands, dead ends, multiple checkouts.

**Shopping list** (text): one `id:short name` per line. The id is what is matched;
the name is informational. `#` starts a comment.

```
P0244:Salmon 2L
P0607:Ham 250g
```

## Usage

```bash
# Plan and simulate one basket; print KPIs and the comparison
python3 -m supermarket_route route --map data/store_medium.json --list data/basket_example.txt

# Same, but print KPIs while the picker walks (60x faster than real time)
python3 -m supermarket_route route --map data/store_medium.json --list data/basket_example.txt --live --pace 60

# Draw both routes on the map and export the timelines
python3 -m supermarket_route route --map data/store_medium.json --list data/basket_example.txt --draw --trace trace.json

# Compare over many random baskets
python3 -m supermarket_route benchmark --map data/store_medium.json --baskets 30 --size 25 --seed 42

# Generate a store (aisles | L | islands) and a random basket
python3 -m supermarket_route generate --out store.json --width-m 200 --height-m 150 --layout aisles --seed 5
python3 -m supermarket_route basket --map store.json --size 30 --out basket.txt

# Tests
python3 -m unittest discover -s tests -t .
```

Useful options: `--walk-speed` (default 1.2 m/s), `--pick-time` (default 4 s per product),
`--iterations` (solver effort), `--skip-unknown`.

## Method

1. **Distances.** Walking distance between any two access cells is the exact shortest
   path on the 4-connected walkable grid, computed by BFS. Distance fields are cached (LRU).
2. **List-order baseline.** Start at the entrance, visit products in list order, end at the
   checkout nearest the last product.
3. **Optimized route.** Open-path TSP: start → all products (any order) → checkout.
   Nearest-neighbour construction, then 2-opt and Or-opt local search, then iterated local
   search with double-bridge kicks. Every checkout is tried as the end point. The list-order
   path is also a starting point, so the optimized route is never longer than the baseline.
4. **Simulation.** The picker walks the actual grid path cell by cell. Each step takes
   `cell_size / walk_speed`. Each pick adds `pick_time`. The simulation is deterministic.

### KPIs

- **time-to-prepare-basket**: simulated seconds from the entrance until the picker reaches
  the checkout (walking time + picking time).
- **distance-covered**: metres walked.

## Results

These numbers come from `benchmark` on synthetic stores (generated, not real store maps).

| Store | Baskets | Time-to-prepare saving (mean / median / min / max) | Distance saving (mean) | Planning per basket |
|---|---|---|---|---|
| 60 x 40 m, 940 products (`data/store_medium.json`) | 30 x 25 items, seed 42 | 57.9% / 57.6% / 50.9% / 64.1% | 66.0% | ~1.1 s |
| 200 x 150 m, 12,874 products (generated, not committed) | 3 x 40 items, seed 42 | 72.9% (69.7–76.0%) | 76.0% | ~4.6 s |

All 30 medium-store baskets and all 3 hypermarket baskets exceed the 30% target.

Walking time is the dominant cost. Picking time is the same for both routes, so it dilutes
the time saving: with `--pick-time 0` the time saving equals the walking saving.

## Assumptions and limits

- **The baseline is a random list order.** Real customer lists are often not in any useful
  order, so the list-order baseline is a fair comparison. If the list were already sorted
  by aisle, the saving would be smaller. That case is not measured here.
- **The store is synthetic.** The 30% result is shown on generated layouts only. Real
  stores, with more irregular fixtures, will give different numbers. Run the tool on the
  real map to check.
- **Time model.** Walking speed and per-pick time are assumptions (defaults 1.2 m/s and
  4 s). Change them with `--walk-speed` and `--pick-time`.
- **Single entrance and single location per product.** The first `E` is used as the start.
  A product listed twice in the map is rejected, so each product has one location.
- **Resolution.** Movement is 4-connected at the map's `cell_size_m`, so distances are
  Manhattan-like (diagonal shortcuts are not modelled).
- **No opportunistic picking.** The route stops only at products on the list. It does not
  pick items it passes on the way.
- **"Real time"** means the simulated clock, shown live with `--live` (`--pace` sets how fast
  it runs relative to the wall clock). Measured KPIs are simulated, not from a real picker.
- **Scale.** Planning cost is dominated by BFS over the grid: about 1 s per basket on a
  120 x 80 cell map and about 4.6 s on a 400 x 300 cell map. Larger maps would need a
  coarser grid or a cached distance index.
