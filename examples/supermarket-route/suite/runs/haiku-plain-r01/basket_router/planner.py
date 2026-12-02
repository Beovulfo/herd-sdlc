"""Turns a basket into a route: the optimised order and the list-order baseline."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .optimizer import Matrix, optimise_order
from .store import Cell, MapError, Product, StoreMap


@dataclass
class Route:
    name: str
    stops: list[Product]          # products in pick order
    paths: list[list[Cell]]       # paths[k]: cells from point k to point k+1
                                  # (point 0 = entrance, last point = checkout)
    length_m: float

    @property
    def cells(self) -> list[Cell]:
        return [cell for path in self.paths for cell in path]


def distance_matrix(store: StoreMap, products: list[Product]) -> tuple[Matrix, list[Cell]]:
    """Walking distances in metres between entrance, every product access cell, and checkout."""
    points = [store.entrance] + [store.access_cell(p) for p in products] + [store.checkout]
    n = len(points)
    d = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            value = store.distance_m(points[i], points[j])
            if value == float("inf"):
                raise MapError(f"no walking path between {points[i]} and {points[j]}")
            d[i][j] = d[j][i] = value
    return d, points


def make_route(store: StoreMap, name: str, ordered: Iterable[Product]) -> Route:
    stops = list(ordered)
    points = [store.entrance] + [store.access_cell(p) for p in stops] + [store.checkout]
    paths: list[list[Cell]] = []
    length = 0.0
    for a, b in zip(points, points[1:]):
        found = store.shortest_path(a, b)
        if found is None:
            raise MapError(f"no walking path between {a} and {b}")
        cost, path = found
        paths.append(path)
        length += cost * store.cell_size_m
    return Route(name=name, stops=stops, paths=paths, length_m=length)


def plan_list_order(store: StoreMap, products: list[Product]) -> Route:
    """Baseline: pick items in the order the customer wrote them."""
    return make_route(store, "list-order", products)


def plan_aisle_sorted(store: StoreMap, products: list[Product]) -> Route:
    """Stronger baseline: a person sorting the list by shelf position (serpentine by row, then column)."""
    def key(p: Product) -> tuple[int, int]:
        x, y = store.access_cell(p)
        return (y, x if y % 2 == 0 else -x)

    return make_route(store, "aisle-sorted", sorted(products, key=key))


def plan_optimised(
    store: StoreMap,
    products: list[Product],
    seed: int = 0,
    ils_iterations: int = 200,
) -> Route:
    """Optimised: shortest open walk from entrance through all items to checkout."""
    if not products:
        return make_route(store, "optimised", [])
    d, _ = distance_matrix(store, products)
    order = optimise_order(d, len(products), seed=seed, ils_iterations=ils_iterations)
    return make_route(store, "optimised", [products[i - 1] for i in order])
