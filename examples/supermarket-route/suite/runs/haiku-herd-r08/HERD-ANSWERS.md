# ANSWERS: supermarket-route-optimizer

## First assumption vs decision
- First assumed: a map is a picture or CAD file. Decided: a text scenario file, since no format was given. Two forms of the same idea: a GRID of characters (# blocked or shelf, . walkable, S start, E checkout) or an EDGES graph (`a b weight`), then PRODUCTS (`id:short name@row,col` for a grid, `id:short name@node` for a graph).
- First assumed: the list is a file. Decided: a LIST section in the scenario or `--list FILE`. It holds `id:short name`, one per line or comma separated. A separate `--list` replaces a LIST section.
- First assumed: "time" is only walking. Decided: time = distance / walk speed (1 cell per second) + pick seconds (5 per item), both settable (`--walk-speed`, `--pick-seconds`). The basket is ready when the picker reaches E (S if no E) after the last pick. Distance is in cells (or edge weight).
- First assumed: only one picker. Decided: one picker, no congestion, no one-way aisles.

## Accepts / does / refuses
- Product on a walkable cell: picked standing there. Product on a blocked cell (shelf): picked from any 4-neighbour walkable cell, whichever gives the shortest route. Graph: picked at the node.
- Moves are 4-directional (no diagonals) for grids; all walkable cells cost 1.
- Optimization: shortest-path distances between pickup points, then the best order from S to E. Exact (Held-Karp) up to 12 items, nearest-neighbour plus 2-opt beyond. Duplicate ids in the list: refused. Two PRODUCTS lines with the same id and different data: refused (contradiction). Same name on different ids: both kept (ids identify).
- Baseline: list-order visits products in the customer's list order, same path rules, same S and E.
- Refuses (stderr message, non-zero exit, no traceback): missing or unreadable file, no GRID/EDGES section, ragged or empty grid, unknown characters, no S, multiple S, list id not in PRODUCTS, id given with a name that differs from the map, product position out of range, requested product unreachable from S, E unreachable, empty list. Unreachable products that are NOT requested are ignored (cannot change the answer).
- Output (stdout): `ROUTE <strategy>: id:name ...`, then one line per step, `step N move r,c distance=D time=T` or `step N pick id:name at r,c distance=D time=T`, then `KPI strategy=... time-to-prepare-basket=T distance-covered=D`. `--compare` prints the two KPI lines and `SAVING time=P% distance=P%` (P of list-order). `--strategy list-order|optimized` (default optimized). Numbers printed with %g.
- One step = one event line (a move onto an adjacent cell or one pick). In graph mode a move goes to the next node on the path.

## Scope kept out
No GUI, no map editor, no live ordering of several baskets.
