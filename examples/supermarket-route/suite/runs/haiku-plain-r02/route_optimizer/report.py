"""Text and SVG reporting for simulated routes."""

from __future__ import annotations

from .simulator import RunResult
from .store import Store


def format_summary(result: dict) -> str:
    base: RunResult = result["baseline"]
    opt: RunResult = result["optimized"]
    rows = [
        ("", "list-order", "optimized", "saving"),
        (
            "time-to-prepare-basket",
            f"{base.time_to_prepare_s:.1f} s",
            f"{opt.time_to_prepare_s:.1f} s",
            f"{result['time_saving_pct']:.1f} %",
        ),
        (
            "distance-covered",
            f"{base.distance_m:.1f} m",
            f"{opt.distance_m:.1f} m",
            f"{result['distance_saving_pct']:.1f} %",
        ),
        ("steps (cells)", str(base.steps), str(opt.steps), ""),
    ]
    widths = [max(len(r[i]) for r in rows) for i in range(4)]
    lines = ["  ".join(cell.ljust(widths[i]) for i, cell in enumerate(r)).rstrip() for r in rows]
    lines.insert(1, "-" * len(lines[0]))
    return "\n".join(lines)


def write_svg(store: Store, runs: list[tuple[str, str, RunResult]], path: str, cell_px: int = 8) -> None:
    """Draw the store and the given routes. ``runs`` = [(label, colour, RunResult), ...]."""
    w, h = store.width * cell_px, store.height * cell_px
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
    ]
    for i, walkable in enumerate(store.walkable):
        if not walkable:
            x, y = store.xy(i)
            parts.append(
                f'<rect x="{x * cell_px}" y="{y * cell_px}" width="{cell_px}" height="{cell_px}" fill="#9aa0a6"/>'
            )
    for label, colour, run in runs:
        pts = " ".join(
            f"{x * cell_px + cell_px / 2:.1f},{y * cell_px + cell_px / 2:.1f}"
            for x, y in (store.xy(c) for c in run.trace)
        )
        parts.append(
            f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="2" '
            f'stroke-opacity="0.8"><title>{label}</title></polyline>'
        )
    ex, ey = store.xy(store.entrance)
    cx, cy = store.xy(store.checkout)
    parts.append(f'<circle cx="{ex * cell_px + cell_px / 2}" cy="{ey * cell_px + cell_px / 2}" r="{cell_px}" fill="#1a73e8"/>')
    parts.append(f'<circle cx="{cx * cell_px + cell_px / 2}" cy="{cy * cell_px + cell_px / 2}" r="{cell_px}" fill="#d93025"/>')
    parts.append("</svg>")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))
