# ANSWERS

## First assumptions vs decisions
- First assumed: a graph of waypoints. Decided: a character grid (any layout, big, shelves as walls) plus product table, since the request says MAP with products localised.
- Input: one text file, sections MAP, PRODUCTS, LIST. MAP rows: `#` wall/shelf, `.` floor, `S` start, `E` checkout (exactly one each; rows equal width). PRODUCTS: `id:short-name:row:col` (0-based). LIST: `id:short name` per line; id must exist; the name is informational and must match the map's name if present, else refused. `--list F` replaces LIST.
- Product on a floor cell is picked there; on a `#` cell it is picked from the nearest 4-adjacent floor cell (the optimizer chooses). Two products may share a cell (both counted). One id given twice in PRODUCTS with different data: refused. Duplicate id in LIST: refused (one product, one pick).
- Refused with one stderr line, non-zero exit, no traceback: missing/unreadable file, empty file, missing section, ragged grid, no or several S/E, bad line, unknown id, name mismatch, product out of grid, product with no reachable floor neighbour, product unreachable from S, E unreachable.
- Empty LIST: allowed, route S to E, saving 0.0%.
- Time model: 1 s per step, 5 s per pick; time-to-prepare-basket = walk to E included. Optimizer: exact (permutation/DP) up to 9 items, nearest neighbour + 2-opt above; distances by BFS.
- Output (stdout, default): `order: <ids>`, `optimized: distance=<n> time=<s>`, `baseline: ...`, `saving: time=<p>% distance=<p>%` (1 decimal). `--trace` prints per-step lines `t=<s> pos=<r>,<c> dist=<n> picked=<k>` for each route before the summary.
- 30% claim: measured by the simulator on generated maps (seeded, random list order) not hard-coded; generator is routeopt.generate.
- Other readings, all served by the program itself: LIST items separated by newlines or by commas; an item is `id:short name` or `id` alone (names may contain spaces; CRLF and blank lines ignored); PRODUCTS with or without a header line (`id:name:row:col`, a first line whose last two fields are not integers). Coordinates are 0-based row:col, documented; 1-based is not guessed. Not served: markers drawn inside the grid, waypoint graphs (out of scope).
