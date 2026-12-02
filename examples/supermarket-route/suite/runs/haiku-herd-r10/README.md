# routeopt: supermarket picking-route optimizer

Finds the walking order that prepares a customer basket fastest, and compares it with the
list-order route (items in the order the customer wrote them).

## Input

- Map (JSON): `{"grid": [...], "start": [x, y], "end": [x, y] (optional), "products": [{"id", "name", "x", "y"}]}`
  - `grid`: rows of text. `.` walkable, `#` blocked (walls, shelves). `grid[y][x]`.
  - A product on a walkable cell is picked there. A product on a shelf (`#`) is picked from the
    first reachable adjacent walkable cell, checked in N, E, S, W order.
- List: `id:name` per line or comma-separated; bare ids also accepted. Order = customer order.

## Model

- One cell = 1 m; walking speed 1 cell/s; 5 s per item picked (`--speed`, `--pick-seconds`).
- `time-to-prepare-basket` = walking time + pick time, ending at the last pick (or at `end` if given).
- `distance-covered` = cells walked.
- Order: exact Held-Karp for up to 10 items; nearest neighbour + 2-opt above that.

## Commands

```
python3 -m routeopt optimize --map store.json --items 1:milk,2:eggs
python3 -m routeopt simulate --map store.json --list list.txt          # step-by-step trace, both routes
python3 -m routeopt simulate --map store.json --items 1:milk,2:eggs --summary
python3 -m routeopt benchmark --scenarios 40 --seed 1                  # seeded optimized vs list-order
```

Refused input prints one `error:` line to stderr and exits 2. Unrequested broken products print
a `warning:` and are skipped.

## Tests

```
python3 -m unittest discover -s tests -t . -p 'test_*.py'
```

## Known limits

- The >30% figure is measured on seeded synthetic scenarios (aisle, open, ring, random layouts,
  8-15 items, 5 s per pick). Small lists, tiny stores or pick time dominating can give a lower saving;
  a random layout can cut the start into a small pocket, giving 0% saving on tiny lists.
- Real store maps, one-way aisles, congestion and several pickers are not modelled.
- Shelf picks use a fixed access order (N, E, S, W), not the nearest access cell.
- Lists above 10 items are optimized heuristically, not proven optimal.
- Step records are simulated time, not wall-clock streaming.
