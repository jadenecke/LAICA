"""Zoom logic (T063): FR-010a/b, research R14."""

from __future__ import annotations

from laica.core.models import ViewerState, ZoomLevel
from laica.core.zoom import available_levels, carry_over, fit_scale, step, toggle

FIT, Z50, Z75, Z100 = ZoomLevel.FIT, ZoomLevel.Z50, ZoomLevel.Z75, ZoomLevel.Z100


def test_all_levels_when_fit_is_small() -> None:
    # 6000x4000 photo in a 1200x800 view: fit = 20 %
    assert available_levels((6000, 4000), (1200, 800)) == [FIT, Z50, Z75, Z100]


def test_skips_levels_not_larger_than_fit() -> None:
    # 2000x1000 in 1200x900: fit = 60 % → 50 % is skipped
    assert available_levels((2000, 1000), (1200, 900)) == [FIT, Z75, Z100]
    # fit = 80 % → only 100 %
    assert available_levels((1000, 500), (800, 900)) == [FIT, Z100]


def test_only_fit_when_fit_is_at_least_100_percent() -> None:
    assert available_levels((640, 480), (1920, 1080)) == [FIT]
    assert available_levels((800, 600), (800, 600)) == [FIT]


def test_fit_scale() -> None:
    assert fit_scale((6000, 4000), (1200, 800)) == 0.2


def test_step_up_and_down() -> None:
    levels = [FIT, Z75, Z100]
    assert step(levels, FIT, +1) is Z75
    assert step(levels, Z75, +1) is Z100
    assert step(levels, Z100, +1) is Z100
    assert step(levels, Z100, -1) is Z75
    assert step(levels, FIT, -1) is FIT
    assert step(levels, Z50, +1) is Z75  # unavailable current level: move from its position


def test_toggle() -> None:
    assert toggle(FIT) is Z100
    assert toggle(Z50) is FIT
    assert toggle(Z100) is FIT


def test_carry_over_clamps_to_lower_level_and_keeps_center() -> None:
    state = ViewerState(zoom=Z75, center=(0.3, 0.7))
    out = carry_over(state, [FIT, Z100])  # 75 % not available for the next photo
    assert out.zoom is FIT
    assert out.center == (0.3, 0.7)
    out = carry_over(ViewerState(zoom=Z100, center=(0.1, 0.2)), [FIT, Z50, Z75, Z100])
    assert out.zoom is Z100 and out.center == (0.1, 0.2)
    out = carry_over(ViewerState(zoom=Z100), [FIT, Z75])
    assert out.zoom is Z75
