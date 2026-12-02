# Supermarket route optimizer

Finds the shortest walk for the delivery guy to collect a customer's basket and reach the checkout,
then compares it with the list-order route.

## Input: store map file

    [map]
    S.#.E
    ...
    [products]
    1:milk@0,3
    [list]
    1:milk
    2:eggs

- Grid characters: `#` obstacle or shelf, `.` floor, `S` start, `E` exit/checkout.
- `ID:short name@row,col` localises each product. On a `#` cell the product is picked from an adjacent floor cell; on a floor cell the delivery guy stands on it.
- `[list]` gives the customer list (`id:short name` per line, or one comma-separated line, or ids only). A separate list file can be passed with `--list`.

## Commands

    python3 -m routeopt.cli solve MAP [--list LIST]      # list order vs optimized, 5 lines
    python3 -m routeopt.cli route MAP [--list LIST]      # optimized order and KPIs
    python3 -m routeopt.cli simulate MAP [--list LIST] [--pace S]   # one JSON line per step
    python3 -m routeopt.cli compare MAP [--list LIST]    # both routes as JSON
    python3 -m routeopt.cli benchmark --seed 7           # seeded benchmark, PASS if saving > 30%

`simulate --pace 1` sleeps one real second per simulated second, for a real-time replay.

## KPIs

- `distance-covered`: number of 4-neighbour steps walked, start to exit.
- `time-to-prepare-basket`: elapsed time when the delivery guy reaches the exit/checkout. A step costs 1 s, a pick costs 2 s.

## Algorithm

Distances are BFS on the grid. Up to 12 products the optimum is exact (Held-Karp). Above 12, nearest neighbour then 2-opt is used. The optimized route is never longer than the list-order route.

## Limits

- Shelf products use one fixed pick cell (the first reachable adjacent floor cell, in the order up, down, left, right).
- The 30% benchmark runs on generated stores only. The list-order baseline is a random order.
- The smallest store is 1x2, because S and E need separate cells.

## Tests

    python3 -m unittest discover -s tests -t . -p "test_*.py"
