"""Continuous zoom model (feature 002 US2: FR-014–FR-017, research H4; T018).

``ViewerState.scale`` is ``None`` for fit-to-window, otherwise the scale relative to the photo's
full size, at most ``MAX_SCALE`` (data-model.md ViewerState).
"""

from __future__ import annotations

import pytest

from laica.core.models import MAX_SCALE, ViewerState
from laica.core.zoom import (
    carry_over,
    clamp_scale,
    effective_scale,
    fit_scale,
    image_rect,
    next_stop,
    toggle,
    zoom_to,
)

FULL = (6000, 4000)
VIEW = (1200, 800)  # fit = 20 %


def test_fit_scale() -> None:
    assert fit_scale(FULL, VIEW) == 0.2
    assert fit_scale((4000, 6000), (1200, 800)) == pytest.approx(800 / 6000)


def test_clamp_scale_limits_and_snap_to_fit() -> None:
    fit = 0.2
    assert clamp_scale(0.1, fit) is None  # below fit → fit
    assert clamp_scale(0.2015, fit) is None  # within 1 % of fit → fit
    assert clamp_scale(0.5, fit) == 0.5
    assert clamp_scale(3.0, fit) == MAX_SCALE == 2.0
    assert clamp_scale(3.0, 2.5) is None  # fit already above 200 %: no zoom


def test_effective_scale() -> None:
    assert effective_scale(None, 0.2) == 0.2
    assert effective_scale(0.63, 0.2) == 0.63


def _point_at(state: ViewerState, rel: tuple[float, float]) -> tuple[float, float]:
    x, y, w, h = image_rect(state, FULL, VIEW)
    return x + rel[0] * w, y + rel[1] * h


@pytest.mark.parametrize("factor", [1.19, 1.5, 3.0, 0.8])
@pytest.mark.parametrize("anchor", [(600.0, 400.0), (450.0, 380.0), (700.0, 430.0)])
def test_zoom_keeps_anchor_in_place(factor: float, anchor: tuple[float, float]) -> None:
    """SC-003: the point under the pointer stays within 2 px (away from the image edges)."""
    state = ViewerState(scale=0.5, center=(0.5, 0.5))
    x, y, w, h = image_rect(state, FULL, VIEW)
    rel = ((anchor[0] - x) / w, (anchor[1] - y) / h)
    new = zoom_to(state, 0.5 * factor, anchor, FULL, VIEW)
    px, py = _point_at(new, rel)
    assert abs(px - anchor[0]) <= 2 and abs(py - anchor[1]) <= 2


def test_zoom_from_fit_keeps_anchor() -> None:
    state = ViewerState()
    anchor = (300.0, 200.0)  # a quarter into the photo
    new = zoom_to(state, 0.6, anchor, FULL, VIEW)
    assert new.scale == 0.6
    px, py = _point_at(new, (0.25, 0.25))
    assert abs(px - anchor[0]) <= 2 and abs(py - anchor[1]) <= 2


def test_zoom_clamps_centre_at_edges() -> None:
    state = ViewerState(scale=1.0, center=(0.5, 0.5))
    new = zoom_to(state, 2.0, (0.0, 0.0), FULL, VIEW)  # anchor at the very corner
    x, y, w, h = image_rect(new, FULL, VIEW)
    assert x <= 0 and y <= 0 and x + w >= VIEW[0] and y + h >= VIEW[1]


def test_zoom_out_past_fit_returns_to_fit() -> None:
    new = zoom_to(ViewerState(scale=0.3), 0.05, (600.0, 400.0), FULL, VIEW)
    assert new.scale is None


def test_next_stop_from_any_scale() -> None:
    fit = 0.2
    assert next_stop(0.63, fit, +1) == 0.75
    assert next_stop(0.63, fit, -1) == 0.5
    assert next_stop(None, fit, +1) == 0.5
    assert next_stop(0.5, fit, -1) is None
    assert next_stop(1.0, fit, +1) == 2.0
    assert next_stop(2.0, fit, +1) == 2.0  # top stays
    assert next_stop(1.4, fit, +1) == 2.0


def test_next_stop_skips_stops_not_above_fit() -> None:
    fit = 0.6  # 50 % is not larger than fit
    assert next_stop(None, fit, +1) == 0.75
    assert next_stop(0.75, fit, -1) is None
    assert next_stop(None, 2.5, +1) is None  # fit above 200 %: nothing to zoom to


def test_toggle() -> None:
    assert toggle(None, 0.2) == 1.0
    assert toggle(0.63, 0.2) is None
    assert toggle(None, 1.2) is None  # 100 % is not larger than fit


def test_carry_over() -> None:
    state = ViewerState(scale=0.63, center=(0.3, 0.7))
    kept = carry_over(state, 0.2)
    assert kept.scale == 0.63 and kept.center == (0.3, 0.7)
    assert carry_over(state, 0.7).scale is None  # next photo's fit is larger than the scale
    assert carry_over(ViewerState(), 0.2).scale is None


def test_gesture_keeps_its_first_point_after_a_clamp() -> None:
    """A wheel / pinch gesture keeps the photo point it started on (feature 007 follow-up): a clamp
    at the edges in one step does not add up; once the photo is large enough, the point is back
    under the pointer."""
    from laica.core.models import ViewerState
    from laica.core.zoom import effective_scale, fit_scale, image_rect, relative_point, zoom_to

    full, vp = (6000, 4000), (1440, 820)  # at fit the photo is narrower than the view
    pos = (vp[0] * 0.4, vp[1] * 0.45)
    state = ViewerState()
    point = relative_point(state, pos, full, vp)
    for _ in range(12):
        state = zoom_to(state, effective_scale(state.scale, fit_scale(full, vp)) * 2 ** 0.25, pos, full, vp, point)
    x, y, w, h = image_rect(state, full, vp)
    assert abs(x + point[0] * w - pos[0]) < 0.5 and abs(y + point[1] * h - pos[1]) < 0.5
