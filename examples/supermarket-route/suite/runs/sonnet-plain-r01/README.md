# routeopt – supermarket picker route optimizer

Stdlib-only Python (3.9+). Works on any grid layout (aisles, free-form islands, L-shaped, 200x120+ cells).

```
python3 -m routeopt generate --layout aisles --width 100 --height 60 --lshape --list-size 30 -o store.json --list-out list.txt
python3 -m routeopt run --map store.json --list list.txt --html replay.html --log --steps-csv steps.csv
python3 -m routeopt run ... --live          # real-time KPI ticker in the terminal
python3 -m routeopt bench                   # savings across layouts / list sizes
python3 -m unittest discover -s tests
```

**Map** (JSON): `grid` rows using `#` wall, `S` shelf, `.` floor, `E` entrance (start), `K` checkout (end);
`products`: `{id, name, x, y}` (a shelf cell, picked from any adjacent reachable aisle cell); `cell_size_m`.
**List** (text): one `id:short name` per line (`#` comments ok). Unknown ids are an error; name mismatches and duplicates warn.

**How it works**: BFS shortest paths on the grid -> distance matrix -> open-path TSP (entrance -> items -> checkout):
exact Held-Karp for <=12 items, otherwise nearest-neighbour + 2-opt + Or-opt + iterated local search. A layered DP then
picks the best aisle cell for each product. The baseline walks the list in the given order using the same shortest paths,
so the savings come only from the ordering.

**KPIs**: *time to prepare basket* = walking (distance / speed) + pick time per item, until the basket reaches the
checkout; distance covered likewise. Defaults 1.0 m/s and 8 s/pick are assumptions - set `--walk-speed`/`--pick-time`.
The HTML replay animates both pickers side by side with live KPIs (play, step, scrub).
Picking time is identical in both routes, so savings shrink as pick time grows or lists get very short.
