# suprouter – supermarket picking-route optimizer

Finds the shortest route for the person preparing a basket (entrance → every product → checkout)
on **any** store layout, then simulates the walk step by step with live KPIs and compares it with
walking the customer's list in the order written.

Pure Python 3 standard library – nothing to install.

## Quick start
```bash
python3 -m suprouter generate --layout islands --width 120 --height 80 --products 1500 \
        --out store.json --list-out list.txt --list-size 40      # or bring your own map + list
python3 -m suprouter route --map store.json --list list.txt --ascii --html replay.html
python3 -m suprouter route --map store.json --list list.txt --live --speedup 120   # paced in real time
python3 -m suprouter benchmark                                    # many stores x lists
python3 -m unittest discover -s tests
```
`route` prints a lockstep log (sim time, metres walked, items picked for both routes at every pick and
every `--tick` seconds), a KPI table (**time-to-prepare-basket**, **distance-covered**, saving %,
PASS/NOT MET for the 30 % target), the pick order, an optional ASCII map of the route and an
animated HTML replay (two dots walking, counters ticking).

## Inputs
* **Map** (JSON, see `examples/aisles.json`): `layout` is a character grid – `#` wall/shelf, `.` floor,
  `S` entrance, `C` checkout (several of each allowed) – plus `products: [{id, name, x, y}]`,
  `cell_size_m`. A product on a shelf is picked from any adjacent walkable cell. Layout is arbitrary:
  aisles, islands, irregular rooms, one-way-free corridors; only connectivity matters.
* **Shopping list**: one `id:short name` per line (`#` comments, duplicates merged). Unknown ids are rejected.

## How it works
1. Exact shortest paths (BFS on the real grid, so shelves/walls are respected) between all pick cells.
2. Ordering = travelling-salesman path with fixed start/end: exact DP for ≤ 8 items (including the
   choice of pick side), Held-Karp for ≤ 12, otherwise nearest-neighbour + 2-opt + Or-opt in iterated
   local search under a time budget (`--time-limit`), then a polish on the true cost.
3. Given the order, the best pick cell per product, entrance and checkout are chosen exactly (layered DP).
4. Baseline **list order** gets the same step 3, so it is not handicapped: savings come from ordering only.

Time model (configurable): walk 1.2 m/s, 8 s per item picked. "Basket ready" = last item picked
*and* arrived at checkout. The distance is the same for both routes' pick times, so picking
time dilutes the time saving relative to the distance saving.

## Results (synthetic stores, random unsorted lists, defaults)
108 baskets over 3 layouts × 2 stores (60×40 cells) × list sizes 5/15/40:

| items | mean time saving | worst case | mean distance saving |
|---|---|---|---|
| 5  | ~28-38 % | **3.9 %** | 33-46 % |
| 15 | 47-51 % | 38.7 % | 60-65 % |
| 40 | 57-61 % | 54.3 % | 75-78 % |

Overall mean 46.7 %, 94/108 baskets above 30 %. An 80-item basket in a 220×140 store: 138 min → 34 min (−75 %),
optimized in ~5 s. 10-item lists: 36/36 above 30 % (min 32.5 %).

**Caveats – read before claiming the 30 % target**
* The 30 % goal holds reliably for lists of ~10+ items. For very short lists (≈5) the saving is
  ~30 % on average and can be close to zero: with few items there is little to reorder, and fixed pick time counts for both.
* Results come from *generated* stores and *random* lists. Real lists are often partly grouped by category, which
  shrinks the baseline's waste; validate on your real maps and orders.
* The speed / pick-time constants are assumptions, not measured values.
* Not modelled: congestion, one-way aisles, cart size/weight limits, chilled-item ordering constraints, multi-floor
  stores (model as one map joined by stair/lift cells) and diagonal walking (4-connected moves).
