"""Static SVG rendering of both walking routes over the store map."""
from __future__ import annotations

from pathlib import Path

from .simulator import RunResult
from .store import StoreMap


def render_svg(store: StoreMap, runs: list[RunResult], out: str | Path, px_per_cell: int = 4) -> None:
    W, H = store.width * px_per_cell, store.height * px_per_cell
    colors = ["#d62728", "#2ca02c", "#1f77b4", "#ff7f0e"]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'<rect width="{W}" height="{H}" fill="#fafafa"/>',
    ]
    for y, row in enumerate(store.rows):
        for x, ch in enumerate(row):
            if ch == "#":
                parts.append(
                    f'<rect x="{x * px_per_cell}" y="{y * px_per_cell}" '
                    f'width="{px_per_cell}" height="{px_per_cell}" fill="#bbbbbb"/>'
                )
    for p in store.products.values():
        cx, cy = (p.shelf_cell[0] + 0.5) * px_per_cell, (p.shelf_cell[1] + 0.5) * px_per_cell
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{px_per_cell * 0.35}" fill="#7a5c99"/>')
    for idx, run in enumerate(runs):
        pts = " ".join(
            f"{(c[0] + 0.5) * px_per_cell:.1f},{(c[1] + 0.5) * px_per_cell:.1f}" for c in run.path
        )
        parts.append(
            f'<polyline points="{pts}" fill="none" stroke="{colors[idx % len(colors)]}" '
            f'stroke-width="1.5" stroke-opacity="0.85"/>'
        )
    ex, ey = store.entrance
    px_, py_ = store.packing_point
    parts.append(f'<circle cx="{(ex + .5) * px_per_cell}" cy="{(ey + .5) * px_per_cell}" r="{px_per_cell}" fill="black"/>')
    parts.append(f'<rect x="{px_ * px_per_cell}" y="{py_ * px_per_cell}" width="{px_per_cell * 2}" height="{px_per_cell * 2}" fill="black"/>')
    legend_y = 14
    for idx, run in enumerate(runs):
        parts.append(
            f'<text x="8" y="{legend_y + idx * 16}" font-size="12" fill="{colors[idx % len(colors)]}" '
            f'font-family="sans-serif">{run.label}: {run.time_to_prepare_s / 60:.1f} min, '
            f'{run.distance_m:.0f} m</text>'
        )
    parts.append("</svg>")
    Path(out).write_text("\n".join(parts), encoding="utf-8")
