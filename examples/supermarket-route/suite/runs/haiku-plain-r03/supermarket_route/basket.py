"""Customer shopping list parsing: one "id:short name" entry per line.

The product id is what is matched against the map; the short name after the colon is
informational. Blank lines and lines starting with '#' are ignored. A product requested
twice is picked once.
"""
from __future__ import annotations

from .store import Product, Store


def parse_shopping_list(text: str) -> list:
    entries = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        pid, _, name = line.partition(":")
        pid = pid.strip()
        if not pid:
            raise ValueError(f"shopping list line has no product id: {raw!r}")
        entries.append((pid, name.strip()))
    return entries


def resolve_basket(store: Store, entries: list) -> tuple:
    """Return (products in list order without duplicates, unknown product ids)."""
    seen = set()
    items: list = []
    unknown: list = []
    for pid, _ in entries:
        if pid in seen:
            continue
        seen.add(pid)
        product: Product | None = store.products.get(pid)
        if product is None:
            unknown.append(pid)
        else:
            items.append(product)
    return items, unknown
