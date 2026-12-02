# ANSWERS

## First assumptions vs decisions
- First assumed: one big-O route solver. Decided: shortest walking paths on a grid (BFS) between picks, then order the picks (exact brute force up to 8 items, nearest neighbour + 2-opt above), start and end at station S.
- Time: 1 s per cell step, 5 s per pick. Time-to-prepare-basket = last pick finished plus return to S (basket handed over at the station). Distance = cells walked, including return.
- Why 30% is plausible: list order is random vs layout, so it zigzags; ordering picks cuts walking by far more than 30%. Fixed pick time dilutes savings, so fixtures use 10+ items.

## Map input (accepts / does / refuses)
- Accepts: text file, `GRID` line, rows of `#` (shelf/obstacle), `.` (floor), `S` (exactly one station), `END`, then `PRODUCTS` lines `<id>:<short name> @ <row>,<col>` (0-based, row first). The product cell must be a `#`; it is picked from any of its 4 neighbours that is floor.
- Refuses (one stderr message, exit 2): missing/unreadable file; ragged rows; no or several S; unknown characters; product outside grid; product on a floor cell; product with no walkable neighbour reachable from S; the same id twice with different name or position (contradiction); an exact duplicate line is accepted once. Two different ids at the same cell are both kept (collision: both must be picked).
- Other readings (inline ids in cells, x,y order) are not supported by the file format; the criteria fix one format and say so.

## List input
- Accepts: one `<id>:<short name>` per line, blank lines ignored, order = customer's order. Id must exist in the map; the name must match the map's short name (mismatch refused). Empty list: route is S to S, 0 distance, 0 time, saving reported as 0%, exit 0. Duplicate id in list: picked once.
- Refuses: missing file, line without colon, empty id, id not in map, unreachable product (requested entries always fail the run).

## CLI and output
`python3 -m router --map M --list L` prints for each of `OPTIMIZED` and `BASELINE`: `STEP n kind=move|pick pos=r,c [id=ID] distance=D time=T` per unit, then `KPI route=<name> time_to_prepare=T distance=D`, then `SAVING time=P%` and `SAVING distance=P%`.

## Fixtures
`fixtures/small`, `fixtures/aisles` (supermarket with parallel aisles), `fixtures/big` (200x200 generated), each with a list in non-optimal order.

## Scope kept out
No GUI, no multi-picker, no congestion, no real store import.

## Single-file form and --summary
The map file may end with an optional `LIST` block (`<id>:<short name>` lines); it is used when `--list` is absent. `--summary` prints only the KPI and SAVING lines (no STEP lines). Baseline picks each product from its nearest neighbouring floor cell from the current position (ties: lowest row, then column); optimized chooses cells and order to minimise total time. Hand case `hand`: optimized S->Milk(1,2)->Salt(1,3)->Eggs(1,4)->S = 8 steps + 3 picks*5 = 23 s; list order Eggs,Milk,Salt = 4+2+1+3 = 10 steps = 25 s; saving 2/25 = 8.0%, distance 20.0%.
