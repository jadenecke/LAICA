"""Zoom for the large view (feature 001 FR-010a/b; feature 002 US2, research H4). No Qt.

The zoom is a continuous scale relative to the photo's full size, from fit-to-window up to
``MAX_SCALE`` (200 %). ``ViewerState.scale is None`` means fit: it follows window resizes. The
keys step through ``ZOOM_STOPS``, skipping stops that are not larger than fit.

The view position is a relative centre (0–1 per axis), so it carries over between photos of
different sizes. Zooming with a pointer keeps the photo point under the pointer in place.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Literal

from laica.core.models import MAX_SCALE, ZOOM_STOPS, ViewerState

Size = tuple[int, int]
Point = tuple[float, float]

# Within 1 % of fit counts as fit; stops closer than 1 % to the current scale are skipped.
SNAP = 1.01


def fit_scale(full_size: Size, viewport: Size) -> float:
    fw, fh = max(1, full_size[0]), max(1, full_size[1])
    vw, vh = max(1, viewport[0]), max(1, viewport[1])
    return min(vw / fw, vh / fh)


def effective_scale(scale: float | None, fit: float) -> float:
    return fit if scale is None else scale


def clamp_scale(scale: float, fit: float) -> float | None:
    """Limit to (fit, MAX_SCALE]; at or near fit (or if fit ≥ MAX_SCALE) the result is fit."""
    if scale <= fit * SNAP or fit * SNAP >= MAX_SCALE:
        return None
    return min(scale, MAX_SCALE)


def image_rect(state: ViewerState, full_size: Size, viewport: Size) -> tuple[float, float, float, float]:
    """(x, y, width, height) of the whole photo in view coordinates."""
    fw, fh = max(1, full_size[0]), max(1, full_size[1])
    vw, vh = max(1, viewport[0]), max(1, viewport[1])
    s = effective_scale(state.scale, fit_scale(full_size, viewport))
    dw, dh = fw * s, fh * s
    if state.scale is None:
        return (vw - dw) / 2, (vh - dh) / 2, dw, dh
    cx, cy = state.center
    x = (vw - dw) / 2 if dw <= vw else vw / 2 - cx * dw
    y = (vh - dh) / 2 if dh <= vh else vh / 2 - cy * dh
    return x, y, dw, dh


def clamp_center(center: Point, scale: float, full_size: Size, viewport: Size) -> Point:
    """Keep the view inside the photo where the photo is larger than the view."""
    fw, fh = max(1, full_size[0]), max(1, full_size[1])
    vw, vh = max(1, viewport[0]), max(1, viewport[1])

    def clamp(c: float, d: float, v: float) -> float:
        if d <= v:
            return 0.5
        half = v / (2 * d)
        return max(half, min(1 - half, c))

    return clamp(center[0], fw * scale, vw), clamp(center[1], fh * scale, vh)


def relative_point(state: ViewerState, pos: Point, full_size: Size, viewport: Size) -> Point:
    """The photo point (0–1 per axis, clamped) shown at view position ``pos``."""
    x, y, w, h = image_rect(state, full_size, viewport)
    rx = (pos[0] - x) / w if w > 0 else 0.5
    ry = (pos[1] - y) / h if h > 0 else 0.5
    return min(1.0, max(0.0, rx)), min(1.0, max(0.0, ry))


def zoom_to(state: ViewerState, scale: float | None, anchor: Point | None, full_size: Size,
            viewport: Size, point: Point | None = None) -> ViewerState:
    """New state at ``scale`` (clamped); the photo point under ``anchor`` stays in place.

    Without an anchor the centre is kept. Only clamping at the photo's edges moves the anchor.
    ``point`` (0–1 per axis): the photo point to keep under ``anchor`` instead of the one under it
    now — a continuous wheel / pinch gesture keeps its first point, so a clamp at the edges in one
    step does not add up over the following steps.
    """
    fit = fit_scale(full_size, viewport)
    target = None if scale is None else clamp_scale(scale, fit)
    if target is None:
        return replace(state, scale=None)
    center = state.center
    if anchor is not None:
        rel = point if point is not None else relative_point(state, anchor, full_size, viewport)
        vw, vh = max(1, viewport[0]), max(1, viewport[1])
        dw, dh = max(1, full_size[0]) * target, max(1, full_size[1]) * target
        # x' = vw/2 − cx'·dw' must equal anchor − rel·dw'.
        center = ((vw / 2 - anchor[0]) / dw + rel[0], (vh / 2 - anchor[1]) / dh + rel[1])
    elif state.scale is None:
        center = (0.5, 0.5)
    return replace(state, scale=target, center=clamp_center(center, target, full_size, viewport))


def centred_on(state: ViewerState, scale: float | None, pos: Point | None, full_size: Size,
               viewport: Size) -> ViewerState:
    """Zoom to ``scale`` with the photo point under ``pos`` moved to the view centre (Z, keys)."""
    fit = fit_scale(full_size, viewport)
    target = None if scale is None else clamp_scale(scale, fit)
    if target is None:
        return replace(state, scale=None)
    if state.scale is None:
        center = relative_point(state, pos, full_size, viewport) if pos is not None else (0.5, 0.5)
    else:
        center = state.center
    return replace(state, scale=target, center=clamp_center(center, target, full_size, viewport))


def next_stop(scale: float | None, fit: float, direction: Literal[-1, 1]) -> float | None:
    """The next zoom stop up or down from any scale; stops not larger than fit are skipped."""
    current = effective_scale(scale, fit)
    stops = [s for s in ZOOM_STOPS if s > fit * SNAP]
    if direction > 0:
        up = [s for s in stops if s > current * SNAP]
        return min(up) if up else scale
    down = [s for s in stops if s * SNAP < current]
    return max(down) if down else None


def toggle(scale: float | None, fit: float) -> float | None:
    """Fit ↔ 100 %; from any other scale back to fit."""
    if scale is None:
        return 1.0 if fit * SNAP < 1.0 else None
    return None


def carry_over(state: ViewerState, new_fit: float) -> ViewerState:
    """Keep scale and centre for the next photo, unless its fit is already that large."""
    if state.scale is not None and state.scale > new_fit * SNAP and state.scale <= MAX_SCALE:
        return replace(state)
    return replace(state, scale=None)
