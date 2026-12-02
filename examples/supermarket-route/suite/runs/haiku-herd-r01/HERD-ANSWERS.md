# Answers: supermarket route optimizer

## What I first assumed, and what I decided
- First assumed: "best route" = shortest walk. Decided: the KPI is time, defined as 1 s per step plus 5 s per pick (constants, flags `--step-seconds`, `--pick-seconds`). With constant picks, shortest walk and shortest time give the same order.
- First assumed: the picker ends at the last item. Decided: the picker starts at the map's `start` cell (packing station) and returns to it, since the basket is handed over there. Both strategies use this same rule, so the comparison is fair.
- First assumed: the 30% claim holds in general. It cannot: it holds on a benchmark we define. **Assumption: the >30% saving is measured on the fixed input files `benchmarks/demo_map.json` (41x25 aisle store, 60 products) and `benchmarks/demo_list.txt` (25 items in random order), not on every store or list.** A rough nearest-neighbour estimate on it gave about 49%.
- Baseline: "list-order" visits products in the order of the shopping list, walking the shortest path between consecutive ones and back to start.

## Inputs: exactly what the program accepts
- Map: JSON file with `grid` (list of equal-length strings; `#` blocked, `.` walkable), `start` [row, col] (must be walkable), `products` [{`id`, `name`, `pos` [row, col]}]. Product on a blocked (shelf) cell: picked from any walkable 4-neighbour. Product on a walkable cell: picked from that cell. Both readings are served. Ids identify a product; two products with the same id and different data are refused; two products at the same position are both kept and both picked.
- List: text file, entries `id:short name`, separated by newlines or by commas; blank lines ignored; an id alone is accepted; the name is compared to the map's name ignoring case and surrounding spaces. A list entry whose id is not on the map, or whose name differs, is refused. Duplicate ids in the list are picked once. An empty list is refused.
- Movement: 4-neighbour steps, cost 1.

## What it refuses (one stderr message, non-zero exit, no traceback)
Missing or unreadable file, malformed JSON or rows of unequal length, bad `start`, unknown product id, name mismatch, empty list, a requested product unreachable from start (the whole run fails, because the basket cannot be completed). Unrequested products that are unreachable are ignored.

## Commands
- `python3 -m routeopt compare --map M --list L [--min-saving N]`: prints `optimized distance=D time=T`, `list-order distance=D time=T`, `saving=P%`; with `--min-saving` exits 1 if saving <= N.
- `python3 -m routeopt simulate --map M --list L --strategy optimized|list-order`: one line per step (a move to a neighbouring cell, or a pick), each with running time and distance, then a final line `KPI time_to_prepare_basket=T distance_covered=D`.
- Algorithm: exact (Held-Karp over products and their access cells) for up to 10 products; above 10, nearest-neighbour plus 2-opt with one access cell per product (the cell nearest the start), and the list order is also tried as a start. Distances are BFS walks on the grid; only the cells needed are searched.

## Criteria
C1-C4 quote the human; C5 refusals; C6 defines a step. Hand case: tiny 1x5 corridor (optimized 8 steps, list-order 10).

## Not proven
Real stores, other lists, optimality above 7 items (checked by brute force only up to 7).
