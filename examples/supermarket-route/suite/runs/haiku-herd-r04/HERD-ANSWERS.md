# Answers

First assumption: a picker walks a store grid, visits items, and an optimizer reorders them.
After thinking it through:

- Stack: Python 3 standard library, `python3 -m routeopt MAP LIST [--summary] [--pick-seconds S] [--step-seconds S]`.
- Map file: grid lines ('#' blocked, '.' floor, 'S' start and checkout, exactly one), a line `---`, then `ID:short name:row,col` (0-based). Product on a blocked cell is picked from any 4-adjacent floor cell; on a floor cell, picked there. Refused: no S, two S, ragged rows, unknown grid char, product out of bounds, same ID twice (contradiction), no `---`. Two different IDs on one cell are both kept.
- List file: `id:short name` per line, or entries comma-separated on one line; blank lines, spaces, CRLF ignored. Same id twice = two picks. Refused: unknown id, name differing from the map's, empty list, malformed entry.
- Refused for reachability: a requested product with no access cell reachable from S. A map product nobody requested that is unreachable is ignored (cannot change the answer).
- Time model (assumed, configurable): 1 s per cell step, 5 s per pick. time-to-prepare-basket = steps*step_s + picks*pick_s; distance-covered = cells moved. Both routes start and end at S.
- Optimized route: exact (brute force/DP) up to 8 items, otherwise nearest-neighbour plus 2-opt; never worse than the list order (list order is a fallback). Distances by BFS from each item.
- Step: start, each one-cell move, each pick, end. One JSON line per step, flushed. Summary lines: `list-order: distance=D time=T`, `optimized: ...`, `saving: P%`.
- 30% claim: shown on a stated seeded multi-aisle demo store and 20 seeded stores, not guaranteed for every layout. Recorded as a known limit.
- Not added: GUI, multiple pickers, per-product pick times.
- Hand case: tests/fixtures/tiny.map with list B7,A1,C3: list 14 steps, optimized 10 steps.
