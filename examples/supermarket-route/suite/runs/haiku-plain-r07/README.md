# Supermarket route optimiser

Finds the walking route a delivery guy should take to pick a customer's list
inside a supermarket of any layout, and compares it with the list-order route.
Standard library only (Python 3.10+).

## Inputs

**Store map (JSON)** — the grid is the walkable floor plan, products are
localised on their shelf cells:

```json
{
  "name": "My store",
  "cell_size_m": 0.5,
  "grid": ["##########", "#S.......#", "#.#####..#", "#########P"],
  "products": [{"id": "SKU-1", "short_name": "MILK 1L", "x": 3, "y": 1}]
}
```

`#` = wall/fixture (never walkable), any other character = floor. `S` marks the
entrance (route start), `P` the packing point (route end). Explicit
`"entrance": [x, y]` / `"packing_point": [x, y]` are accepted instead.
A product's shelf cell is blocked; it is picked from an adjacent floor cell.

**Shopping list** — `id:short name` entries, separated by newlines or commas:

```
SKU-00012:MILK 1L
SKU-00481:BREAD
SKU-02093
```

## Usage

```bash
# 1. Make a big synthetic supermarket (100 m x 70 m, 4.6k products) for testing
python3 -m route_optimizer generate --out store.json

# 2. Compare list-order vs optimised route, with live KPIs at 600x real time
python3 -m route_optimizer compare --map store.json --list list.txt --realtime 600

# 3. Full step trace, SVG of both routes, JSON KPIs
python3 -m route_optimizer compare --map store.json --list list.txt --trace \
        --svg routes.svg --json kpis.json

# 4. Benchmark over random shopping lists
python3 -m route_optimizer bench --map store.json --items 20 --trials 30

# Tests
python3 -m unittest discover -s tests
```

## How it works

1. **Distances** (`routing.py`): 8-connected A* / Dijkstra on the grid. Diagonal
   moves are allowed only when both orthogonal neighbours are walkable, so the
   walker never cuts through shelf corners. Walking distances between the
   entrance, every pick cell and the packing point form a matrix.
2. **Stop order**: exact Held-Karp DP for up to 12 products; above that, a
   multi-start nearest-neighbour + 2-opt + Or-opt local search.
3. **Simulation** (`simulator.py`): the walker moves cell by cell along the real
   shortest path to each stop. Each step advances the clock by
   `step_length / walk_speed`; each pick costs `pick_time`. Snapshots are emitted
   per step, so KPIs are live.
4. **KPIs**
   - *time-to-prepare-basket*: seconds from entrance until the basket is at the
     packing point with all items in it.
   - *distance-covered*: metres walked.

Defaults: walk speed 1.2 m/s, pick time 8 s per item, packing time 0 s. Override
with `--walk-speed`, `--pick-time`, `--pack-time`.

Both routes use the same pick cell per product (the walkable side nearest the
entrance), so the comparison is fair.

## Results (synthetic store, 100 m x 70 m, default parameters)

Benchmark, time-to-prepare saving of optimised vs list-order:

| store | items | lists | mean | min | max | >= 30% |
|---|---|---|---|---|---|---|
| 100 m x 70 m | 20 | 30 | 55.2% | 44.5% | 62.6% | 30/30 |
| 100 m x 70 m | 40 | 10 | 63.0% | 58.9% | 66.4% | 10/10 |
| 300 m x 200 m | 30 | 5 | 68.7% | 63.5% | 72.2% | 5/5 |

**Read these numbers with the baseline in mind.** The list-order route is what
the customer typed, which is essentially random with respect to the layout, so it
is a weak reference. Against a simple nearest-neighbour route on the same
20-item lists, the optimiser's distance is on average 14% shorter (max 27%).
The time saving against nearest-neighbour is smaller still, because the fixed
pick time is the same in both. Results also depend on the layout and on the
walk-to-pick time ratio. The synthetic store is a model, not real store data.

Performance: about 1 s per 20-item comparison (including startup) on the 100 m
store; about 13 s per comparison on the 300 m store (600 x 400 cells). The distance matrix
dominates the cost.

## Limitations

- Each product has one pick cell. Products shelved on both sides of an aisle
  are handled by a fixed choice, not by choosing the better side per route.
- The grid resolution sets the accuracy (0.5 m by default).
- The synthetic layout is only a stand-in for a real store plan.
