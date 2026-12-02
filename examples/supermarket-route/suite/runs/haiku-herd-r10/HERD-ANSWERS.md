# Answers

## First assumption vs decision
- First assumed: a free-form "map". Decided: a JSON grid (walkable '.', blocked '#'), start and optional end (checkout) cell, products with id, short name and cell. One cell = 1 m, walking 1 m/s, pick 5 s per item (all configurable via CLI flags). Time = distance/speed + picks, so picking time dilutes the saving; the >30% claim is MEASURED by the benchmark, not assumed.
- "Any layout / very big": any connected or disconnected grid; scale target 300x300 cells, 2000 products, 50-item list, under 20 s. Distances by BFS from each needed cell; order by nearest-neighbour plus 2-opt/or-opt (exact DP for <= 10 items).
- "List-order route": visit products in the customer's list order, shortest path between consecutive stops, same start/end, same pick times.

## Inputs: accepted, done, refused
- Map: JSON as above. A product on a blocked (shelf) cell is picked from any adjacent walkable cell (nearest by route); a product on a walkable cell is picked there. Refused (stderr, exit non-zero, no traceback): missing/unreadable file, invalid JSON, ragged grid, unknown characters, start/end blocked or out of range, product out of range, product with no walkable access, duplicate product id with different data (contradiction). Two different products on the same cell are both kept and both picked.
- List: one `id:short name` per line, or comma-separated; bare id accepted; blank lines ignored. Refused: empty list, unknown id, name that contradicts the map's name for that id, same id twice with different names. Same id repeated identically counts once. A requested product unreachable from start fails the run (never skipped). Unrelated broken map products (not requested) do not block: only requested ones matter, but contradictory duplicate ids in the map always refuse.

## Steps (KPI trace)
One step = one single-cell move or one pick. Each record carries cumulative distance-covered (cells) and time-to-prepare-basket (s). Both routes (optimized, list-order) are simulated; the final line compares them and prints the saving %. Time-to-prepare ends when the last item is picked and the picker reaches the end cell (if given).

## Not added
No UI, congestion, multi-picker, one-way aisles.
