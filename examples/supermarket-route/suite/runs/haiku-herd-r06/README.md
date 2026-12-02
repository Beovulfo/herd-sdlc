# routeopt: basket route optimizer

Finds a short picking route for one customer's basket in a supermarket map, and compares it
with the route that visits the products in list order.

Python 3 standard library only. No install step.

## Input file

One text file with sections `MAP`, `PRODUCTS` and `LIST`:

```
MAP
S..
...
...
PRODUCTS
101:bread@0,2
102:milk@2,0
103:eggs@0,1
LIST
101:bread
102:milk
103:eggs
```

- `MAP`: one row per line, equal lengths. `S` is the start and packing cell (exactly one),
  `.` is floor, `#` is a shelf or a wall.
- `PRODUCTS`: `id:short name@row,col`. A product on a `.` or `S` cell is picked there.
  A product on a `#` cell is picked from an adjacent floor cell.
  Two products may share a cell. The same id twice with different data is refused.
- `LIST`: one `id:short name` per line, or the id alone. Several entries may share a line,
  separated by commas. A repeated id counts twice and is visited once.
  The list may also come from a second file: `--list FILE`.
- Blank lines and CRLF line ends are ignored.

## Run

```
python3 -m routeopt STORE [--list FILE] [--trace]
```

Output:

```
list-order: distance=10 time=13
optimized: distance=8 time=11
time-saving: 15.4%
```

`--trace` first prints one line per step, for each route:

```
[optimized] step 1 move to (1,0) time=1 distance=1
[optimized] step 3 pick 102:milk at (2,0) time=3 distance=2
```

## Time model

- A move to a 4-connected floor cell: 1 s, 1 distance.
- A pick: 1 s, 0 distance.
- The route ends back at `S`, where the basket is ready.
- `time` is the time to prepare the basket. `distance` is the distance covered.

## Optimization

- Up to 12 stops: exact search (Held-Karp dynamic programming).
- More than 12 stops: nearest neighbour, then 2-opt.
- The optimized route is never longer than the list-order route.
- A shelf product is picked from the adjacent floor cell nearest to `S`, chosen once per product.

## Refusals

Missing or unreadable file, malformed map or product line, zero or several `S`, a product off
the map, an unknown list id, the same id with different data, an empty list, a requested
product that cannot be reached from `S`. Each prints one `error:` line on stderr and exits 1.

A product that is not requested and cannot be reached is skipped with a `warning:` line on
stderr. The answer does not change, and the exit code is 0.

## Limits

- The 30% saving is shown for random lists of 15 to 40 items on large aisle layouts.
  Lists of 1 to 3 items save less by nature. A one-row corridor saves nothing.
- Above 12 stops the route is a heuristic.
- Movement is 4-connected on a grid. A graph map is not read.
- Not modelled: rush or blocked aisles, several pickers, one-way aisles, carrying capacity,
  real walking speeds.

## Tests

```
python3 -m unittest discover -s tests -t . -p "test_*.py"
```

`tests/gen.py` generates stores and checks reachability by flood fill. It does not import
the package, so the tests do not reuse the code under test.
