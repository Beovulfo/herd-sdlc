# Second look

## Assumptions first, then decisions
- First assumed: a graph of aisles. Decided: the program takes a text grid; a graph is out of scope (note as decision).
- "best route" = minimum total walking distance (4-neighbour moves, unit cost) visiting every product pick point from S and ending at E; time = step_seconds(1)*steps + pick_seconds(2)*picks, both overridable by flags. Pick time is constant for both routes, so savings come from distance.
- Baseline = visit products in list order using shortest paths, then exit. Same time model.
- Exact optimum (DP) up to 12 products, nearest neighbour + 2-opt above; brute-force checked <=7.

## Inputs (what is accepted / done / refused)
Map file: `[map]` grid rows (`#` obstacle/shelf, `.` floor, `S` one start, `E` one exit; ragged rows, unknown chars, missing S/E, 2 S/E refused), `[products]` lines `ID:short name@row,col`. A product on a floor cell is picked by standing there; on a `#` cell from any adjacent floor cell. Out-of-grid, malformed line, same ID with different data: refused. Same ID repeated identically: accepted once. Different IDs with the same name or same cell: both kept.
List: `[list]` lines (or a separate file) `id:short name`; also accepted: one comma-separated line, or ids only (name from map). Unknown id, name differing from the map, empty list: refused. Duplicate identical entries collapse to one. Order of the list = list-order baseline.
A requested product with no reachable pick point, or an unreachable exit: refused naming the product. Unrequested unreachable products are ignored (cannot change the answer).
CLI: `solve FILE` (prints 5 summary lines), `route`, `simulate` (JSON line per step), `compare`, `benchmark --seed N` (prints PASS if total saving >30%). All errors: one stderr line, exit 1, no traceback.
Step: one move to a 4-adjacent cell, one pick, or the exit; each carries cumulative distance and time.
