# Supermarket route optimizer

Plans the walk of a picker who gathers a customer's basket, and simulates it step by step
with two KPIs: **time-to-prepare-basket** and **distance-covered**. It compares the optimized
route with the list-order route (the order the customer wrote the products in).

Python 3 standard library only.

## Scenario file

```
GRID                      # or EDGES (graph) instead of GRID
S.#...                    # '#' shelf or wall (blocked), '.' walkable, S start, E checkout
..#...
...E..
PRODUCTS
1:milk@1,4                # id:short name@row,col  (grid)
2:eggs@0,3                # id:short name@node     (graph)
LIST
2:eggs, 1:milk            # id:short name, one per line or comma separated
```

Graph maps use `EDGES` with lines `nodeA nodeB weight`; the start node is `S`, the checkout `E` is optional.
A product on a shelf (`#`) is picked standing on any walkable neighbour.
The customer list can also come from a file: `--list FILE` (replaces the LIST section).

## Run

```
python3 -m supermarket.cli SCENARIO                 # optimized route, step by step
python3 -m supermarket.cli SCENARIO --strategy list-order
python3 -m supermarket.cli SCENARIO --compare       # both KPIs and the saving
python3 -m supermarket.cli SCENARIO --delay 0.2     # live view, one step every 0.2 s
```

Output:

```
ROUTE optimized: 2:eggs 1:milk
step 1 move 0,1 distance=1 time=1
...
step 7 pick 1:milk at 0,5 distance=5 time=15
...
KPI strategy=optimized time-to-prepare-basket=16 distance-covered=6
```

Options: `--walk-speed` (cells per second, default 1), `--pick-seconds` (default 5).

## Time model

- Walking one cell (or one edge of weight `w`) takes `w / walk-speed` seconds.
- Each pick takes `pick-seconds`.
- The basket is ready when the picker reaches E (S when there is no E), after the last pick.

## Algorithm

- The objective is walking distance. Pick time is the same for every order, so the shortest walk is also the fastest basket.
- Up to 12 products: exact (Held-Karp over subsets, with the pickup cell in the state).
- More than 12 products: nearest neighbour, then 2-opt on product-to-product distances, then the best pickup cells for that order. The list order is kept when it is shorter.

## Tests

```
python3 -m unittest discover -s tests -t .
```

Each module covers one criterion or attack. `tests/test_benchmark.py` runs a 200 by 200 store with five seeded 30-item lists and asserts a saving above 30% on each.

## Limits

- Real store floor plans, one-way aisles, congestion and several pickers are not modelled.
- Above 12 products the order is a heuristic, not proven optimal.
- Tiny lists (about 8 items or fewer) can save less than 30%; the hand case in the tests saves 27.3%.
