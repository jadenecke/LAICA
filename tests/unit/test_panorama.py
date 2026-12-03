"""Shift between two photos by phase correlation (feature 004 US3, T045; research T6)."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from laica.core.panorama import measure_shift, to_grey
from tests.helpers import scenes


def grey(img: Image.Image) -> np.ndarray:
    return to_grey(img)


@pytest.mark.parametrize("step", [12, 40, 90])
def test_horizontal_pan(step: int) -> None:
    a, b = scenes.pan(2, step=step, seed=3, size=(240, 160))
    s = measure_shift(grey(a), grey(b))
    # The camera turns right, so the content moves left in the next frame.
    assert s.dx == pytest.approx(-step / 240, abs=0.01)
    assert abs(s.dy) <= 0.01 and s.peak > 0.1


def test_identical_frames_do_not_move() -> None:
    a = scenes.scene("forest", 2)
    s = measure_shift(grey(a), grey(a))
    assert (s.dx, s.dy) == (0.0, 0.0) and s.peak > 0.5


def test_exposure_difference_does_not_change_the_shift() -> None:
    a, b = scenes.pan(2, step=30, seed=5, size=(240, 160))
    dark = b.point(lambda v: v // 3)
    s = measure_shift(grey(a), grey(dark))
    assert s.dx == pytest.approx(-30 / 240, abs=0.01)


def test_vertical_and_portrait_pans() -> None:
    a, b = scenes.pan(2, step=36, seed=8, size=(240, 160))
    # Rotated by 90°: the pan runs down a portrait frame.
    ra, rb = a.rotate(-90, expand=True), b.rotate(-90, expand=True)
    s = measure_shift(grey(ra), grey(rb))
    assert abs(s.dx) <= 0.01 and abs(s.dy) == pytest.approx(36 / 240, abs=0.01)


def test_mismatched_sizes_are_cropped() -> None:
    a = scenes.scene("water", 1, size=(256, 170))
    b = a.crop((0, 0, 250, 170))
    s = measure_shift(grey(a), grey(b))
    assert abs(s.dx) <= 0.02
