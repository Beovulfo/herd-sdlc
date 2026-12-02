# Answers: route-optimizer

## What I first assumed, then decided
- "MAP": first guessed a graph or image. Decided a text grid file, 4-connected, 1 cell = 1 m. Sections: GRID (`#` blocked or shelf, `.` aisle, `S` entrance, `E` checkout, equal-width rows; exactly one S and one E) and PRODUCTS (`id|short name|x|y`, x column, y row, 0-based from top-left). Refused: unequal rows, unknown characters, missing S/E, coordinates outside the grid, a product on a wall cell with no walkable neighbour, a missing section.
- Product cell: on a `#` shelf cell it is picked from any 4-adjacent walkable cell (optimizer chooses the best one); on an aisle cell it is picked standing there. Both readings are served. Several products may share a cell (all counted).
- Product identity is the id. The same id twice in the map with different name or position: refused. Identical repeat: accepted once.
- "list (id:short name)": one `id:short name` per line, or comma-separated on one line, or a bare id; blank lines and CRLF ignored. Id must exist in the map. A given name that differs from the map's name (case and surrounding spaces ignored) is refused as a contradiction. A repeated id with the same name is collapsed to one visit; with a different name it is refused. Empty list: refused.
- Route: starts at S, visits every requested product once, ends at E (delivery guy returns to checkout/pack station). A product that cannot be reached from S, or E unreachable: refused with a message naming it (a requested entry that is unreachable always fails).
- Time model (fixed, not configurable): walk 1 cell/s, pick 3 s per item. Time = moves + 3 x items. Distance = cells moved. These are assumptions; stated in notes.
- Baseline: visit products in list order (shortest path between consecutive stops, nearest pick cell chosen greedily by shortest path), from S to E. Same time model.
- Optimizer: BFS distances between stops, exact (DP over subsets) up to 12 items, nearest-neighbour plus 2-opt beyond; pick cell chosen per item. Must finish 40 items on 300x300 within 30 s.
- "Best route": exact minimum distance for up to 7 items is tested against brute force; beyond that a heuristic, listed in known_limits.
- "Real time" KPIs: running t and d printed on every step line; no sleeping/animation, no UI.
- CLI: `python3 -m routeopt simulate --map M --list L` (steps then summary), `python3 -m routeopt summary --map M --list L` (three summary lines only), `python3 -m routeopt benchmark` (generated stores, prints saving per scenario, exit 1 if any <= 30%).
- Summary lines: `optimized: time=Ts distance=D`, `baseline: time=Ts distance=D`, `saving: P%` where P = 100*(baseline-optimized)/baseline, one decimal. Hand case: S..E corridor, list P1,P2,P3: optimized 6 cells/15 s, baseline 14 cells/23 s, saving 34.8%.
- Errors: one `error: ...` line on stderr, exit 2, never a traceback.

## Not added
No GUI, no multi-picker, no congestion, no weights or fragility rules.
