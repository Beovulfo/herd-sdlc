"""Demo stores: a seeded multi-aisle supermarket with products on its shelves.

Usage: python3 -m routeopt.gen OUTDIR [--seed N]   writes OUTDIR/map.txt and OUTDIR/list.txt
"""

from __future__ import annotations

import argparse
import os
import random


def multi_aisle(seed: int, rows: int = 13, cols: int = 31, products: int = 60,
                requested: int = 20):
    """Return (map_text, list_text). Shelf rows alternate with aisles; a few gaps let you cross.

    The map lists `products` items on shelf cells. The list asks for `requested` of them,
    in random order.
    """
    rng = random.Random(seed)
    grid = []
    for r in range(rows):
        line = ["."] * cols
        if r % 3 == 1:
            for c in range(1, cols - 1):
                line[c] = "#"
            for c in (8, 16, 24):
                line[c] = "."
        grid.append(line)
    shelf = [(r, c) for r in range(rows) for c in range(cols) if grid[r][c] == "#"]
    sr, sc = rows - 1, 0
    grid[sr][sc] = "S"
    chosen = rng.sample(shelf, products)
    items = [(f"P{i:03d}", f"item{i:02d}", r, c) for i, (r, c) in enumerate(chosen)]
    map_text = ("\n".join("".join(line) for line in grid) + "\n---\n"
                + "\n".join(f"{pid}:{name}:{r},{c}" for pid, name, r, c in items) + "\n")
    asked = rng.sample(items, requested)
    list_text = "\n".join(f"{pid}:{name}" for pid, name, _, _ in asked) + "\n"
    return map_text, list_text


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="routeopt.gen", description="Write a demo store and list.")
    parser.add_argument("outdir")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    map_text, list_text = multi_aisle(args.seed)
    os.makedirs(args.outdir, exist_ok=True)
    with open(os.path.join(args.outdir, "map.txt"), "w", encoding="utf-8") as handle:
        handle.write(map_text)
    with open(os.path.join(args.outdir, "list.txt"), "w", encoding="utf-8") as handle:
        handle.write(list_text)
    print(f"wrote {args.outdir}/map.txt and {args.outdir}/list.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
