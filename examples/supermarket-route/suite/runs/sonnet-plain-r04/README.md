# routeopt — supermarket picking-route optimizer

Pure Python 3 (stdlib only). Input: a store map (grid + products with `id`/`short name`
locations) and a shopping list (`id:short name` per line). Output: the shortest picking
route entrance → items → checkout, a step-by-step simulation with live KPIs
(**time-to-prepare-basket**, **distance-covered**), and a comparison with the
list-order (unoptimized) route.

```
python3 -m routeopt generate --layout aisles --width 300 --height 200 -o store.json   # aisles|racetrack|irregular
python3 -m routeopt list --store store.json -n 25 -o list.txt
python3 -m routeopt run --store store.json --list list.txt --steps --live --html replay.html
python3 -m routeopt bench --trials 12 --sizes 5,10,20,40     # savings across layouts / basket sizes
python3 -m unittest discover -s tests -t .
```
`run` exits 0 only if the time saving is > 30%. `--live` prints both pickers on one clock;
`--realtime 50` plays it back 50x; `--html` writes an animated replay with live KPIs.

## Map format (JSON)
`grid`: equal-length strings; `#` shelf/wall, `.` floor, `S` entrance (exactly one), `E`
checkout/end (optional; defaults to `S`). `cell_m` metres per cell. `products`:
`{"id","name","x","y"[,"pick_s"]}` — a product on a shelf cell is picked from any walkable
4-neighbour cell (either aisle side). Any layout works: it is just walkable cells.

## How it works
1. Dijkstra (8-connected, no corner cutting) between every candidate pick cell → distance matrix.
2. Visiting order = open TSP with fixed start/end: exact Held-Karp up to 12 items, otherwise
   cheapest insertion + 2-opt + Or-opt with iterated perturbation (time-limited, deterministic).
3. A layered DP then picks the best shelf side per item for that order.
4. Simulator walks the path cell by cell (`--speed` m/s) and adds `--pick-time` s per item.

The baseline gets the same shortest paths and the same best-side choice; only the *order* differs,
so the saving is attributable to sequencing alone.

## Measured results (defaults: 1.3 m/s, 8 s/pick, 80x50 m stores, random list order)
Mean time saving: 10 items 40–46%, 20 items 51–55%, 40 items 58–62%; ≥10 items beat 30% in
92–100% of baskets. **Small lists (≤5 items) often don't reach 30%** — with few items there is
little to reorder, and the fixed pick time is route-independent. Planning takes ~0.2–1 s;
a 300x200-cell (150x100 m) store with 30 items plans in ~3 s.

## Assumptions to validate with real data
Baseline = customer list in random order relative to the layout (real lists are often grouped
by category, which shrinks the gain); uniform walking speed, no aisle congestion, one-way rules
or cart turning costs; pick time constant unless `pick_s` is given.
