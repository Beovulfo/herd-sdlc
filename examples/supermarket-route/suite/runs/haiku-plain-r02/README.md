# Supermarket route optimizer

Finds a short walking route for the delivery guy who prepares a customer's basket,
and simulates it step by step against the customer's list order so the two can be
compared with live KPIs:

* **time-to-prepare-basket**: seconds from leaving the entrance until the basket is at the checkout
* **distance-covered**: metres walked

Standard library only (Python 3.10+).

## Inputs

**Store map** (JSON). Any layout works: aisles, islands, dead ends, irregular shapes.

```json
{
  "name": "Demo store",
  "cell_size_m": 0.5,
  "grid": ["X........", ".........", "..#####..", ".........", "E........"],
  "products": [{"id": "P00001", "short_name": "Milk 1L", "x": 3, "y": 2}]
}
```

- `#` = obstacle (shelf, wall, pillar). Any other character is walkable.
- `E` = entrance (start), `X` = checkout (delivery point).
- A product sits on a cell (`x` = column, `y` = row). The shopper picks it from any walkable
  4-neighbour of that cell.

**Basket** (text, one product per line, in the customer's list order):

```
P00012:Milk 1L
P00407:Bread 500g
# comments and blank lines are ignored
```

## Usage

```bash
# synthetic store (for testing; use your own map in production)
python3 -m route_optimizer generate --width 200 --height 140 --seed 3 --out examples/store_large.json

# compare list order vs optimized on a basket file
python3 -m route_optimizer run --map examples/store_medium.json --basket examples/basket_15.txt

# play the walk back in real time (20x speed) with live KPIs
python3 -m route_optimizer run --map examples/store_medium.json --basket examples/basket_15.txt --realtime 20

# random basket, plus outputs: route picture and KPIs as JSON
python3 -m route_optimizer run --map examples/store_hypermarket.json --random 40 \
    --svg route.svg --json kpis.json

# benchmark the savings over many random baskets
python3 -m route_optimizer bench --trials 20 --sizes small,medium,large --basket-sizes 10,20,40

python3 -m unittest discover -s tests -t .
```

Options: `--walk-speed` (m/s, default 1.2), `--pick-time` (s per item, default 6.0).

## How it works

1. **Distances.** Breadth-first search on the grid gives the exact walking distance between
   any two stops, so the planner respects walls and aisles. One BFS per distinct pick cell.
2. **Order.** Baskets of up to 10 items are solved exactly (Held-Karp dynamic programming).
   Larger baskets use nearest-neighbour construction followed by 2-opt and Or-opt local search
   (moving segments of 1–3 items, in either direction). The result is never longer than the list order.
3. **Pick cells.** For the chosen order, a Viterbi pass picks one access cell per product, so the
   planned distance equals what the simulator walks.
4. **Simulation.** The delivery guy walks one cell at a time. Each step costs
   `cell_size / walk_speed` seconds and each pick costs `pick_time`. Both routes use the same
   model, so the comparison is fair.

## Results (synthetic stores, `bench`, 20 random baskets per row)

Full output: `examples/bench_results.txt`. Baskets are random, so the list order is also random
relative to the layout. This is a worst case for a customer's list, not the typical one.

| store (cells) | basket | median time saving | min | max | trials ≥ 30 % |
|---|---|---|---|---|---|
| small (40×30) | 10 | 29.5 % | 20.0 % | 40.9 % | 50 % |
| small (40×30) | 20 | 36.6 % | 31.1 % | 42.6 % | 100 % |
| small (40×30) | 40 | 42.5 % | 38.9 % | 49.7 % | 100 % |
| medium (100×70) | 10 | 42.4 % | 22.7 % | 50.6 % | 80 % |
| medium (100×70) | 20 | 49.3 % | 42.1 % | 60.9 % | 100 % |
| medium (100×70) | 40 | 57.0 % | 47.0 % | 61.0 % | 100 % |
| large (200×140) | 10 | 45.6 % | 34.4 % | 55.3 % | 100 % |
| large (200×140) | 20 | 58.1 % | 47.0 % | 63.7 % | 100 % |
| large (200×140) | 40 | 66.8 % | 61.4 % | 69.4 % | 100 % |

Planning time for a 60-item basket on a 300×200 store is about 2 s including simulation.

**The 30 % target is met at the median for every store size and basket of 20 items or more, and in every trial for those rows.** It is
not met in every trial: small stores with 10-item baskets fall short in half the trials. The
savings depend on store size, basket size, and how the list order relates to the layout.

## Assumptions and limits

- The time model is simple: constant walking speed, constant pick time, no turn penalties,
  no queues or aisle congestion. Real supermarkets will shift the absolute numbers. The
  relative saving is what the demo measures.
- Because the pick time is the same for both routes, the time saving is always smaller than the
  distance saving (for example 47.8 % time versus 59.2 % distance on the demo basket).
- The optimizer is a heuristic above 10 items. It is not proven optimal, but it is never worse
  than the list order.
- Store maps are taken as given. Position accuracy depends on the product coordinates.
