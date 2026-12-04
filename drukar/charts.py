"""Text-only charts: line plots drawn with braille dots (2x4 dots per cell)."""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

# Dot (dx, dy) inside a cell -> bit of the braille code point.
_BITS = {
    (0, 0): 0x01, (0, 1): 0x02, (0, 2): 0x04, (0, 3): 0x40,
    (1, 0): 0x08, (1, 1): 0x10, (1, 2): 0x20, (1, 3): 0x80,
}

Cell = Tuple[str, Optional[int]]  # (character, index of the series that owns the cell)


def braille(series: Sequence[Sequence[float]], cols: int, rows: int, lo: float, hi: float) -> List[List[Cell]]:
    """Plot each series as a connected line across the whole width.

    Later series win cells they share with earlier ones, so pass the most
    important line last. Returns `rows` lists of `cols` cells.
    """
    width, height = cols * 2, rows * 4
    grid: List[List[Optional[int]]] = [[None] * width for _ in range(height)]
    span = (hi - lo) or 1.0
    for index, values in enumerate(series):
        values = list(values)
        if not values:
            continue
        if len(values) == 1:
            values = values * 2
        n = len(values)
        points = []
        for i, v in enumerate(values):
            x = round(i * (width - 1) / (n - 1))
            y = round((hi - min(max(v, lo), hi)) / span * (height - 1))
            points.append((x, y))
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            steps = max(abs(x1 - x0), abs(y1 - y0), 1)
            for k in range(steps + 1):
                x = round(x0 + (x1 - x0) * k / steps)
                y = round(y0 + (y1 - y0) * k / steps)
                grid[y][x] = index
    out = []
    for r in range(rows):
        cells: List[Cell] = []
        for c in range(cols):
            code, owner = 0, None
            for (dx, dy), bit in _BITS.items():
                idx = grid[r * 4 + dy][c * 2 + dx]
                if idx is not None:
                    code |= bit
                    owner = idx if owner is None else max(owner, idx)
            cells.append((chr(0x2800 + code), owner) if code else (" ", None))
        out.append(cells)
    return out


def nice_range(values: Sequence[float], step: int = 10) -> Tuple[int, int]:
    """Round the value range out to multiples of `step`, keeping some headroom."""
    if not values:
        return 0, step
    lo = math.floor(min(values) / step) * step
    hi = math.ceil(max(values) / step) * step
    if hi - lo < step * 2:
        hi = lo + step * 2
    return max(0, lo), hi


def spread(count: int, cols: int) -> List[int]:
    """Column of each of `count` evenly spaced points across `cols` columns."""
    if count <= 1:
        return [0] * count
    return [round(i * (cols - 1) / (count - 1)) for i in range(count)]
