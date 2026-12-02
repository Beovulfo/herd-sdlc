"""Generated store layouts for tests and the benchmark. Not used by the optimizer itself."""

from .grid import Grid

KINDS = ("aisles", "open", "ring", "random")


def make_rows(kind, width, height, rng):
    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            if kind == "aisles":
                blocked = x % 3 == 1 and 0 < y < height - 1
            elif kind == "open":
                blocked = False
            elif kind == "ring":
                blocked = width // 4 <= x < 3 * width // 4 and height // 4 <= y < 3 * height // 4
            elif kind == "random":
                blocked = rng.random() < 0.25
            else:
                raise ValueError(f"unknown layout kind {kind!r}")
            row.append("#" if blocked else ".")
        rows.append("".join(row))
    return rows


def make_store_data(kind, width, height, n_products, rng):
    """A map dict (same format as the JSON map) with n_products placed at reachable cells."""
    rows = make_rows(kind, width, height, rng)
    grid = Grid(rows)
    start = next(i for i in range(grid.width * grid.height) if grid.open[i])
    dist, _ = grid.search(start)
    candidates = []
    for i in range(grid.width * grid.height):
        if grid.open[i]:
            if dist[i] >= 0:
                candidates.append(i)
        elif any(grid.open[j] and dist[j] >= 0 for j in grid.neighbours_xy(*grid.xy(i))):
            candidates.append(i)
    chosen = rng.sample(candidates, min(n_products, len(candidates)))
    products = []
    for k, cell in enumerate(chosen, start=1):
        x, y = grid.xy(cell)
        products.append({"id": str(k), "name": f"item{k}", "x": x, "y": y})
    sx, sy = grid.xy(start)
    return {"grid": rows, "start": [sx, sy], "products": products}
