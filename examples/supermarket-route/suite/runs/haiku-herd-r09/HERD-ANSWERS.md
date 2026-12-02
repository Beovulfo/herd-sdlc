# ANSWERS: route-optimizer

## What I first assumed, and what I decided
First assumption: a TSP over Euclidean distances between products. Wrong for a store: shelves block walking, so distances must be shortest walking paths around obstacles (BFS on the grid, 4-neighbour moves). Decided: pairwise distances are true walking-path lengths; the tour is nearest-neighbour then 2-opt/Or-opt over them; the list-order baseline walks the real shortest path between consecutive list items.

## Assumptions (all stated, none asked)
- Map format: text file with sections `[grid]` (rows of `#` blocked/shelf, `.` floor, `S` start/checkout, exactly one S), `[products]` (`id:short name @ row,col`, 0-based, row from top) and optional `[list]`. Sections may come in any order; CRLF, blank lines and spaces around `:` and `@` accepted. Any rectangular size/layout; unreachable regions allowed.
- A product on a blocked (shelf) cell is picked from its pick face: the first reachable 4-adjacent floor cell in the order up, left, down, right (fixed per product, not chosen per route; changed from 'nearest on the route' to keep one BFS per stop). On a floor cell, picked standing on it. Two products on one cell are both picked. Distinct ids at the same position are both counted.
- List file: one `id:short name` per line, or comma-separated on one line, or ids only. The map's name wins for display; a list name that differs from the map's name for that id is refused (contradiction). Repeated identical entry: picked once. Unknown id: refused.
- Product identity is the id. Same id twice in the map with different name or position: refused. Same id, same data: accepted once.
- Route starts at S and ends at S (basket handed over at checkout); the basket is ready when the picker is back at S with the last pick done.
- Constants (flags with defaults): walking speed 1.0 m/s, 1.0 m per cell, 5.0 s per pick, no waiting. time = distance/speed + picks x pick_time.
- Time saving = (list_time - optimized_time) / list_time. Pick time is identical in both routes, so the saving is smaller than the distance saving.
- Unreachable requested product: whole run refused with a clear message. Unreachable product not requested: ignored. Empty list: refused (nothing to prepare).
- Scenario set for the >30% claim (stated, reproducible): seeds 0-29, three families (parallel aisles, cross-aisle grid, random obstacles) 10 seeds each, sizes 30x20 up to 200x120, lists of 15-40 products drawn at random in random order. Claim: mean saving > 30% overall and per family. This is a measured result on that set, not a proof for every store.

## Interfaces (what the program accepts / does / refuses)
- `python3 -m routeopt summary MAP [--list LIST]`: stdout exactly 3 lines: `list-order: distance=D m time=T s`, `optimized: distance=D m time=T s`, `saving: P%` (1 decimal). Also `--speed --pick-time`.
- `python3 -m routeopt simulate MAP [--list LIST] --route list|optimized`: one line per event, flushed live: `step=N t=T distance=D pos=R,C event=move|pick ID|done`; a step is one cell moved or one pick. Final KPI line.
- `python3 -m routeopt benchmark [--check]`: runs the scenario set, prints per-family and overall mean saving; with `--check` exits 1 if overall or any family mean is <= 30%.
- Refusals (stderr, one message, exit 1-2, no traceback): missing/unreadable file, no/multiple S, ragged grid, bad characters, bad row,col, out of range, malformed list line, unknown id, name contradiction, duplicate id with different data, unreachable requested product, empty list.
- Not in scope: GUI, one-way aisles, moving obstacles, multiple pickers.

## Hand case
owned/cases/corridor: 1x7 corridor, S at col 1, Milk col 6, Bread col 2, Eggs col 4. List order 1,2,3 = 5+4+2+3 = 14 m, 29 s; optimized 2,3,1 = 1+2+2+5 = 10 m, 25 s; saving 4/29 = 13.8%.
