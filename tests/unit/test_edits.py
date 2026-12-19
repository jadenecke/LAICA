"""Feature 017: edit geometry (contracts/edits-display.md)."""

from __future__ import annotations

import itertools

import pytest

from laica.core import edits
from laica.core.models import CropRect, PhotoEdit


def _close(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return all(abs(x - y) < 1e-9 for x, y in zip(a, b, strict=True))


def test_four_turns_are_the_identity_and_the_crop_turns_along() -> None:
    e = PhotoEdit(0, CropRect(0.1, 0.2, 0.3, 0.4))
    r = edits.rotate(e, 1)
    assert r.turns == 1 and r.crop is not None
    assert _close((r.crop.x, r.crop.y, r.crop.w, r.crop.h), (1 - 0.2 - 0.4, 0.1, 0.4, 0.3))
    back = edits.rotate(r, -1)
    assert back.crop is not None and _close((back.crop.x, back.crop.y, back.crop.w, back.crop.h), (0.1, 0.2, 0.3, 0.4))
    four = e
    for _ in range(4):
        four = edits.rotate(four, 1)
    assert four.turns == 0 and four.crop is not None
    assert _close((four.crop.x, four.crop.y, four.crop.w, four.crop.h), (0.1, 0.2, 0.3, 0.4))


def test_display_size_and_crop_pixels() -> None:
    assert edits.display_size(6000, 4000, PhotoEdit()) == (6000, 4000)
    assert edits.display_size(6000, 4000, PhotoEdit(1)) == (4000, 6000)
    e = PhotoEdit(1, CropRect(0.25, 0.5, 0.5, 0.25))
    assert edits.display_size(6000, 4000, e) == (2000, 1500)
    assert edits.crop_pixels(e, 4000, 6000) == (1000, 3000, 3000, 4500)
    assert edits.crop_pixels(PhotoEdit(), 400, 300) == (0, 0, 400, 300)


def test_map_point_and_box_follow_turns_and_crop() -> None:
    e = PhotoEdit(1)  # clockwise: the top-left corner goes to the top-right
    assert _close(edits.map_point(e, 0.0, 0.0), (1.0, 0.0))
    assert _close(edits.map_box(e, (0.1, 0.2, 0.3, 0.1)) or (), (1 - 0.2 - 0.1, 0.1, 0.1, 0.3))
    c = PhotoEdit(0, CropRect(0.5, 0.5, 0.5, 0.5))
    assert _close(edits.map_point(c, 0.75, 0.75), (0.5, 0.5))
    assert edits.map_box(c, (0.0, 0.0, 0.2, 0.2)) is None  # cropped away
    part = edits.map_box(c, (0.4, 0.4, 0.2, 0.2))
    assert part is not None and _close(part, (0.0, 0.0, 0.2, 0.2))  # clipped to the crop


@pytest.mark.parametrize(("orientation", "turns"), list(itertools.product(range(1, 9), range(4))))
def test_stored_crop_maps_back_to_the_stored_frame(orientation: int, turns: int) -> None:
    crop = CropRect(0.1, 0.2, 0.3, 0.4)
    left, top, right, bottom, xmp = edits.stored_crop(PhotoEdit(turns, crop), orientation)
    assert 1 <= xmp <= 8
    # The stored rectangle, shown with the combined orientation, is the crop again.
    corners = [(left, top), (right, top), (left, bottom), (right, bottom)]
    shown = [edits.orient_point(xmp, u, v) for u, v in corners]
    xs, ys = [p[0] for p in shown], [p[1] for p in shown]
    assert _close((min(xs), min(ys), max(xs), max(ys)), (0.1, 0.2, 0.4, 0.6))


def test_stored_orientation_combines_exif_and_turns() -> None:
    assert edits.stored_crop(PhotoEdit(1, CropRect(0, 0, 1, 1)), 1)[4] == 6
    assert edits.stored_crop(PhotoEdit(1, CropRect(0, 0, 1, 1)), 6)[4] == 3
    assert edits.stored_crop(PhotoEdit(3, CropRect(0, 0, 1, 1)), 1)[4] == 8
    assert edits.stored_crop(PhotoEdit(0, CropRect(0, 0, 1, 1)), 8)[4] == 8


def test_constrain_keeps_ratio_minimum_and_bounds() -> None:
    r = edits.constrain((0.1, 0.1, 0.8, 0.8), 1.0, 6000, 4000, 32)
    assert abs((r.w * 6000) / (r.h * 4000) - 1.0) < 1e-6 and r.x + r.w <= 1 and r.y + r.h <= 1
    tiny = edits.constrain((0.5, 0.5, 0.001, 0.001), None, 6000, 4000, 32)
    assert tiny.w * 6000 >= 32 - 1e-6 and tiny.h * 4000 >= 32 - 1e-6
    edge = edits.constrain((0.9, 0.9, 0.5, 0.5), None, 100, 100, 1)
    assert edge.x + edge.w <= 1 + 1e-9 and edge.y + edge.h <= 1 + 1e-9


def test_photo_edit_values() -> None:
    assert PhotoEdit(5).turns == 1 and PhotoEdit(-1).turns == 3 and PhotoEdit().is_none
    with pytest.raises(ValueError):
        CropRect(0.5, 0.5, 0.6, 0.1)
