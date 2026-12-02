# ANSWERS: route-optimizer

## First assumptions, then decisions
- First assumed: a graph or any map format. Decided: one text file, grid based, Python 3 stdlib (`python3 -m routeopt STORE [--list FILE] [--trace]`). A graph map is not read (known limit).
- Map file: `MAP` section (rows of `S` start/packing cell, `#` shelf or wall, `.` floor; exactly one S, rows equal length), then `PRODUCTS` section: `id:short name@row,col`, then optional `LIST` section (or `--list FILE`): one `id:short name` per line. Blank lines and CRLF ignored.
- Product placement: on a floor cell, or on a shelf `#` cell (picked from any adjacent floor cell). Several products may share a cell, each counted. Same id twice with different name or location: refused. Product id with a different short name in the list than in the map: refused.
- List: each line is one item; id alone is accepted; a repeated id is two items, visited once. Id not in map: refused.
- Time model: 1 s per cell move (4-connected), 1 s per pick, return to S at the end (basket is ready at the packing station). One step = one line of --trace: a move (1 s, 1 distance) or a pick (1 s, 0 distance).
- Baseline: visit list order, shortest paths between stops. Optimized: exact tour search up to 12 stops, nearest neighbour + 2-opt above; never worse than list-order (fallback to list order if it is better).
- Output: `list-order: distance=D time=T`, `optimized: distance=D time=T`, `time-saving: P%` (one decimal).
- Refused (stderr, exit 1, no traceback): missing/unreadable file, malformed map or product line, 0 or several S, product off the map or in an unreachable place when requested, unknown list id, contradictory ids, empty list. An unreachable product that is NOT requested is skipped with a warning.
- Risk medium. The 30% claim: demonstrated on large aisle layouts with random lists of 15-40 items; shown as not proven for 1-3 item lists.
