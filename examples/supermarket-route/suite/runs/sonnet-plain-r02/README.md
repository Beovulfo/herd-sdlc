# routeopt — supermarket picking-route optimizer

Pure-Python (stdlib only, Python ≥3.9). Works on any grid map: aisles, islands, pillars, dead ends.

```
python3 -m routeopt generate --width 160 --height 100 --products 1500 -o store.json
python3 -m routeopt sample-list store.json -n 40 -o list.txt      # lines like  P00042:Milk
python3 -m routeopt optimize  store.json list.txt                 # order + KPI table
python3 -m routeopt simulate  store.json list.txt                 # step log, both routes, one clock
python3 -m routeopt simulate  store.json list.txt --animate --speed 40   # live ASCII view + KPIs
python3 -m routeopt simulate  store.json list.txt --csv steps.csv        # every step of both routes
python3 -m routeopt benchmark --runs 3
python3 -m unittest discover -s tests
```

## Map format
JSON: `layout` (rows; `.` floor, `S` start/entrance, `E` packing station, anything else = obstacle),
`cell_size_m`, and `products` (`id`, `name`, and `x`,`y` or `locations: [[x,y],...]`). A product sits on a
shelf cell; the picker stands on any adjacent walkable cell. A product with several locations may be taken from the nearest.
Shopping list: one `id:short name` per line (matched by id).

## How it works
1. BFS on the real map from every pick-face cell → exact walking distances (no straight-line assumptions).
2. Open-path TSP from entrance to packing station: exact Held-Karp up to 12 items; above that nearest-neighbour +
   2-opt + Or-opt + iterated local search (time-bounded, `--time-limit`).
3. Viterbi pass chooses the best standing cell per product; legs expand to cell-by-cell shortest paths.
4. The list-order baseline uses the *same* pick-face selection and shortest paths, so the saving comes only from visiting order.

## KPIs / time model
`time-to-prepare = walking (distance / --walk-speed, default 1.2 m/s) + picking (--pick-time per item, default 8 s)`,
measured from start until the basket reaches the packing station. `distance-covered` is steps × `cell_size_m`.
Both are tracked live per step in `simulate`.

## Results (`benchmark`, random list order as baseline, 16 runs)
Mean time saved 57%. Medium/large/huge stores (25–80 items): 53–79%, every run. Tiny lists in a small store
(10 items, 50×35) save 20–47% — below 30% in 2 of 4 runs, because fixed pick time dominates and there is little walking to remove.
Solve time: <0.5 s up to 25 items, ≈2–4 s for 50–80 items in a 260×160 store.
The baseline is a randomly ordered list; a customer list already sorted by store section would save less.
