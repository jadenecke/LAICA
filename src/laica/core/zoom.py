"""Zoom levels for the large view (FR-010a/b, research R14). Pure functions, no Qt.

Zoom is relative to the photo's full size. ``FIT`` is always available; 50 %, 75 % and 100 % only
when they are larger than the fit-to-window scale.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Literal

from laica.core.models import ViewerState, ZoomLevel

ORDER = [ZoomLevel.FIT, ZoomLevel.Z50, ZoomLevel.Z75, ZoomLevel.Z100]
_EPS = 1e-6


def fit_scale(full_size: tuple[int, int], viewport: tuple[int, int]) -> float:
    fw, fh = max(1, full_size[0]), max(1, full_size[1])
    vw, vh = max(1, viewport[0]), max(1, viewport[1])
    return min(vw / fw, vh / fh)


def available_levels(full_size: tuple[int, int], viewport: tuple[int, int]) -> list[ZoomLevel]:
    fit = fit_scale(full_size, viewport)
    levels = [ZoomLevel.FIT]
    for level in ORDER[1:]:
        scale = level.scale
        assert scale is not None
        if scale > fit + _EPS:
            levels.append(level)
    return levels


def step(levels: list[ZoomLevel], current: ZoomLevel, direction: Literal[-1, 1]) -> ZoomLevel:
    if current in levels:
        idx = levels.index(current)
        return levels[max(0, min(len(levels) - 1, idx + direction))]
    pos = ORDER.index(current)
    candidates = [lv for lv in levels if (ORDER.index(lv) > pos if direction > 0 else ORDER.index(lv) < pos)]
    if not candidates:
        return levels[-1] if direction > 0 else levels[0]
    return candidates[0] if direction > 0 else candidates[-1]


def toggle(current: ZoomLevel) -> ZoomLevel:
    return ZoomLevel.Z100 if current is ZoomLevel.FIT else ZoomLevel.FIT


def carry_over(state: ViewerState, levels: list[ZoomLevel]) -> ViewerState:
    """Keep zoom and centre for the next item; clamp to the nearest available lower level."""
    if state.zoom in levels:
        return replace(state)
    pos = ORDER.index(state.zoom)
    lower = [lv for lv in levels if ORDER.index(lv) < pos]
    return replace(state, zoom=lower[-1] if lower else ZoomLevel.FIT)
