# Supermarket route optimizer

Plans the shortest walking route for the delivery guy who prepares a customer's basket,
for any supermarket layout, and simulates the walk step by step with live KPIs:

- **time-to-prepare-basket**: walking time + picking time, until the basket is at the checkout
- **distance-covered**: metres walked

It compares the optimized route with the **list-order route** (items visited in the order the
customer listed them), which is the baseline the target is measured against.

No dependencies. Node.js 18+.

## Quick start

```sh
npm test                                                   # 10 unit tests
node bin/route.js compare  --map examples/small-store.json --list examples/small-basket.txt
node bin/route.js compare  --map examples/hypermarket.json --list examples/basket-30.txt --svg out/route.svg
node bin/route.js simulate --map examples/hypermarket.json --list examples/basket-30.txt --route optimized --speed 60
node bin/route.js benchmark --runs 30
```

`simulate` prints each pick with its time and distance, and a live status line on a terminal.
`--speed` is simulated seconds per real second (60 = one minute of walking takes one second).
`--no-sleep` runs instantly. `--route list|nearest|optimized` picks the route to walk.

## Inputs

**Map** (JSON):

```json
{
  "name": "Store name",
  "cellSizeM": 0.5,
  "layout": ["##########", "#S.......E", "##########"],
  "entrance": { "x": 1, "y": 1 },
  "checkout": { "x": 9, "y": 1 },
  "products": [ { "id": "4006", "shortName": "Milk 1L", "x": 4, "y": 0 } ]
}
```

- `layout`: one string per row of the floor plan. `.` is walkable aisle floor, `S` is the
  entrance and `E` the checkout (both walkable). Every other character blocks movement
  (shelves, walls, fixtures, columns). Any shape works: open floors, islands, dead ends.
- `cellSizeM`: metres per grid cell. Distances are reported in metres.
- `entrance` / `checkout`: optional if the layout marks the cell with `S` / `E`. Without a
  checkout, the route returns to the entrance.
- `products`: `id`, `shortName`, and the cell `(x, y)` where the product sits. `x` is the column,
  `y` the row, both counted from 0 at the top-left. Products may sit on blocking cells (shelves).

**Shopping list** (text): one product per line, `id:short name`. Lookup is by `id`; the name is
informational. Blank lines and lines starting with `#` are ignored. Order is significant: it defines
the list-order baseline.

```
4002202:Apples 330ml
4000975:Chips 12x
```

Unknown ids are all reported in one error message.

## Method

1. **Access cell per product.** A product is picked from the walkable neighbour cell closest to
   the entrance (or from its own cell if it sits on the floor).
2. **Exact distances.** A BFS from every stop (entrance, each item, checkout) gives the true
   shortest walking distance to every other stop. This is a matrix of `n+2` stops, so it costs
   `n+2` BFS runs, a few milliseconds for a 300×200 store.
3. **Planning.** The route is an open-path travelling-salesman problem with fixed start and end:
   - up to 13 items: exact, via Held-Karp dynamic programming;
   - more: iterated local search (2-opt + or-opt moves, double-bridge kicks), started from
     nearest-neighbour.
4. **Simulation.** The walker follows the real BFS path cell by cell. Each step advances time by
   `cellSizeM / walkSpeedMps`. Each pick adds `pickSeconds`. Simulated KPIs equal the planner's
   closed-form numbers (covered by a test).

Assumptions (configurable with `--walk` and `--pick`): walking speed 1.0 m/s, 10 s per pick.

## Results

Benchmark on synthetic stores (`node bin/route.js benchmark --runs 30`: 30 seeded maps and
baskets per row; the list order is a random basket order, as a customer would give it):

| store | basket | time saving vs list-order, min / mean | distance saving, min / mean |
|---|---|---|---|
| 120×80, 800 SKUs | 10 | 19.0% / 35.4% | 26.9% / 44.8% |
| 120×80, 800 SKUs | 20 | 35.6% / 44.4% | 48.4% / 57.0% |
| 200×150, 2000 SKUs | 10 | 24.9% / 42.0% | 31.2% / 48.3% |
| 200×150, 2000 SKUs | 20 | 33.4% / 52.7% | 41.6% / 61.3% |
| 200×150, 2000 SKUs | 40 | 54.1% / 60.9% | 64.9% / 70.9% |
| 300×200, 3000 SKUs | 20 | 51.4% / 58.0% | 58.1% / 64.6% |
| 300×200, 3000 SKUs | 40 | 60.5% / 65.5% | 68.9% / 73.4% |
| 500×300, 8000 SKUs | 40 | 62.6% / 69.1% | 68.3% / 74.4% |

- **Over 240 runs, 231 saved more than 30% of the time-to-prepare.** The other 9 all have
  10-item baskets: 8 in the 120×80 store and 1 in the 200×150 store. In these cases the list order
  is already close to optimal. The worst run saved 19.0%.
- The 30% target is therefore **met on average and in 96% of simulated runs, not guaranteed for
  every basket**. Small baskets in small stores are the weak case. The hand-drawn
  `examples/small-store.json` with 5 items saves 24.4%, which is below the target.
- Against a reasonable greedy heuristic (nearest-neighbour), the optimized route still saves a
  steady 10–14% of time.
- Optimizer quality: on 36 instances with 8, 11 and 13 items it averaged 0.06% above the exact
  optimum (worst 2.0%). Planning and simulation take 0.2–2 ms per basket on the benchmark stores.

Two things drive the headline number, and both should be stated when quoting it:
the baseline (a random list order is a weak baseline), and the per-pick time (a fixed 10 s per
item dilutes the walking saving on a short basket). Set `--pick` and `--walk` to the values
measured in the real store.

## Limitations

- One floor, one checkout (the route ends there), one walker, and one pick per item.
- A product has one stock location. A duplicate `id` on the map is rejected.
- Each product is picked from one access cell, the aisle nearest the entrance. The planner does
  not choose the side of a shelf.
- Pick time is a constant per item. Not modelled: shelf height, queues, crowding, trolleys, and
  the walker stopping to check items.
- The synthetic maps are only a stand-in. Results on a real store depend on its layout and on
  the true walking and picking times.

## Layout of the code

```
src/grid.js       grid model, BFS shortest paths
src/store.js      map + shopping-list loading, pick cells, stop distance matrix
src/planner.js    list-order, nearest-neighbour, Held-Karp, local search
src/simulate.js   step-by-step simulator, KPIs, closed-form KPIs
src/evaluate.js   list-order vs optimized comparison
src/mapgen.js     seeded synthetic store and basket generator
src/svg.js        route rendering (SVG)
bin/route.js      command-line interface
test/             unit tests (node:test)
examples/         small hand-drawn store, generated 300×200 hypermarket, basket files
```
