# routeopt: supermarket picking-route optimizer

Plans the route a delivery guy takes through a store to collect a customer's
list. It compares the optimized route with the list-order route and reports
`time-to-prepare-basket` and `distance-covered`.

## Inputs

Map file (text):

```
GRID
#######
S.....E
#######
PRODUCTS
P1|milk|5|0
P2|bread|1|2
P3|eggs|3|0
```

- `GRID`: `#` blocked or shelf, `.` aisle, `S` entrance, `E` checkout. Rows have equal width. Exactly one `S` and one `E`.
- `PRODUCTS`: `id|short name|x|y`. `x` is the column and `y` the row, both from 0 at the top-left.
- A product on a `#` cell is picked from any neighbouring aisle cell. A product on an aisle cell is picked standing there.

List file: `id:short name` per line, or comma-separated, or bare ids. Blank lines and CRLF are ignored. A repeated id is visited once.

## Usage

```
python3 -m routeopt simulate --map store.txt --list basket.txt   # every step, then the summary
python3 -m routeopt summary  --map store.txt --list basket.txt   # summary only
python3 -m routeopt benchmark                                    # saving on the benchmark scenarios
```

Example output:

```
step 1 t=1s d=1 at=(1,1) move
...
optimized: time=15s distance=6
baseline: time=23s distance=14
saving: 34.8%
```

## Model

- One cell is 1 m. Walking takes 1 s per cell. Each pick takes 3 s.
- `time` = moves + 3 s per item. `distance` = cells moved, from S to E.
- Up to 12 items: exact (subset dynamic programming over pick order and pick cell).
- More than 12 items: nearest neighbour, then 2-opt and pick-cell re-choice (a heuristic, not proven optimal).
- Baseline: list order, each item from its nearest pick cell.

## Refusals

Exit code 2 and one `error: ...` line on stderr for: a missing or unreadable file, a malformed grid or product line, no S or no E, an unknown product id, an empty list, a product id given twice with different data, a list name that differs from the map name, and a requested product or the checkout that cannot be reached from S. An unrequested unreachable product is skipped.

## Tests

```
python3 -m unittest discover -s tests -t . -p 'test_*.py'
```

Known limits: 4-connected grids only. No real store data, one-way aisles, congestion, several pickers, or walking-speed realism.
