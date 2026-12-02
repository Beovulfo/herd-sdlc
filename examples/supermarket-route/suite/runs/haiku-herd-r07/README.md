# Supermarket route optimizer

Plans the walk of the delivery guy who picks a customer's basket. It compares the
optimized route with the list-order route and reports time-to-prepare-basket and
distance-covered for each, plus the saving.

Standard library only (Python 3). Run from the project root:

    python3 -m router --map fixtures/aisles/map.txt --list fixtures/aisles/list.txt
    python3 -m router --map fixtures/aisles/map.txt --list fixtures/aisles/list.txt --summary

## Inputs

Map file: a grid, then the products with their id, short name and cell (row, col, 0-based).

    GRID
    #######
    S.....#     # shelf or obstacle, . floor, S station (exactly one)
    #.###.#
    #.....#
    #######
    END
    PRODUCTS
    1:Milk @ 2,2
    2:Eggs @ 2,4
    3:Salt @ 0,3
    LIST        # optional: the customer list, if --list is not given
    2:Eggs
    1:Milk
    3:Salt

List file: one `id:short name` per line, in the customer's order. Blank lines are ignored.

Products must sit on a `#` cell. A requested product that no walk from the station
reaches is refused. An unrequested one is skipped with a warning.

## Output

    ROUTE optimized
    STEP 1 kind=move pos=1,1 distance=1 time=1
    STEP 3 kind=pick pos=1,2 id=1 distance=2 time=7
    ...
    ROUTE baseline
    ...
    KPI route=optimized time_to_prepare=23 distance=8
    KPI route=baseline time_to_prepare=25 distance=10
    SAVING time=8.0%
    SAVING distance=20.0%

Each STEP is one cell move (1 s) or one pick (5 s). The route starts and ends at the
station. time-to-prepare-basket is the time of the last step, including the walk back.

Exit codes: 0 served; 2 input refused (one message on stderr); 3 unexpected failure.

## How the route is found

- Up to 8 products: exact search (Held-Karp over subsets), with the access cell chosen inside the search.
- More than 8: nearest neighbour, then 2-opt on the product order. The customer's list order is always a candidate, so the optimized route is never longer than the baseline.
- Baseline: products in list order, each from the access cell nearest the current position.

## Tests

    python3 -m unittest discover -s tests -t . -p "test_*.py"

The tests use an independent flood fill to check routes, baselines, KPIs and refusals.
They cover aisle, open-hall, maze and ring layouts, a 200x200 map with 40 products (under 20 s),
and the saving on the included fixtures and on 20 seeded random lists.

## Limits

- Grid model only: 4-connected cells, shelves are obstacles, no one-way aisles, no congestion, one picker.
- Time model is fixed: 1 s per cell, 5 s per pick. Not measured in the real store.
- Above 8 products the route is a heuristic, not provably optimal.
- The 30% saving holds on the included fixtures and on random lists of 10 or more items, not on every list. A list already in good order saves nothing.
- Other input readings (comma-separated lists, inline ids in cells, x,y coordinates) are not supported. An x,y map is read as row,col and can give a wrong route without an error.
