"""Photo edits: quarter turns and crop (feature 017, contracts/edits-display.md). Pure.

Coordinates are fractions (0–1). The **upright** picture is the stored image with its EXIF
orientation applied (what LAICA shows without an edit; ``Item.full_width`` / ``full_height``); the
**turned** picture is that turned ``edit.turns`` × 90° clockwise; the crop is a rectangle in the
turned picture; the **displayed** picture is the crop of the turned one.
"""

from __future__ import annotations

from collections.abc import Callable

from laica.core.models import CropRect, PhotoEdit

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # x, y, w, h

# Aspect ratios of the crop tool (width / height of the displayed crop; None = free, 0 = original).
ASPECTS: tuple[tuple[str, float | None], ...] = (
    ("Original", 0.0), ("Free", None), ("1:1", 1.0), ("4:3", 4 / 3), ("3:2", 3 / 2), ("16:9", 16 / 9),
    ("5:4", 5 / 4),
)


def _cw(u: float, v: float) -> Point:
    return 1.0 - v, u


def _ccw(u: float, v: float) -> Point:
    return v, 1.0 - u


# EXIF orientation as the map stored image → upright picture, on fractions.
_ORIENT: dict[int, Callable[[float, float], Point]] = {
    1: lambda u, v: (u, v),
    2: lambda u, v: (1.0 - u, v),
    3: lambda u, v: (1.0 - u, 1.0 - v),
    4: lambda u, v: (u, 1.0 - v),
    5: lambda u, v: (v, u),
    6: _cw,
    7: lambda u, v: (1.0 - v, 1.0 - u),
    8: _ccw,
}
_SWAPS = {5, 6, 7, 8}  # orientations that swap width and height


def orient_point(orientation: int, u: float, v: float) -> Point:
    """Where the stored image's point (u, v) is in the picture shown with ``orientation``."""
    return _ORIENT.get(orientation, _ORIENT[1])(u, v)


def _turn(turns: int, u: float, v: float) -> Point:
    for _ in range(turns % 4):
        u, v = _cw(u, v)
    return u, v


def _turn_box(turns: int, x: float, y: float, w: float, h: float) -> Box:
    for _ in range(turns % 4):
        x, y, w, h = 1.0 - y - h, x, h, w
    return x, y, w, h


def rotate(edit: PhotoEdit, quarter: int) -> PhotoEdit:
    """Turn the picture by ``quarter`` × 90° (positive: clockwise); the crop turns with it."""
    q = quarter % 4
    crop = edit.crop
    if crop is not None:
        x, y, w, h = _turn_box(q, crop.x, crop.y, crop.w, crop.h)
        crop = _rect(x, y, w, h)
    return PhotoEdit(edit.turns + q, crop)


def _rect(x: float, y: float, w: float, h: float) -> CropRect:
    """A CropRect with rounding noise removed (values stay inside the picture)."""
    x, y = min(max(x, 0.0), 1.0 - 1e-9), min(max(y, 0.0), 1.0 - 1e-9)
    w, h = min(max(w, 1e-9), 1.0 - x), min(max(h, 1e-9), 1.0 - y)
    return CropRect(x, y, w, h)


def turned_size(width: int, height: int, turns: int) -> tuple[int, int]:
    return (height, width) if turns % 2 else (width, height)


def display_size(width: int, height: int, edit: PhotoEdit) -> tuple[int, int]:
    """Pixel size of the displayed picture for an upright picture of ``width`` × ``height``."""
    tw, th = turned_size(width, height, edit.turns)
    if edit.crop is None:
        return tw, th
    left, top, right, bottom = crop_pixels(edit, tw, th)
    return max(1, right - left), max(1, bottom - top)


def crop_pixels(edit: PhotoEdit, turned_width: int, turned_height: int) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of the crop in the turned picture's pixels (never outside)."""
    c = edit.crop
    if c is None:
        return 0, 0, turned_width, turned_height
    left = min(max(round(c.x * turned_width), 0), turned_width - 1)
    top = min(max(round(c.y * turned_height), 0), turned_height - 1)
    right = min(max(round((c.x + c.w) * turned_width), left + 1), turned_width)
    bottom = min(max(round((c.y + c.h) * turned_height), top + 1), turned_height)
    return left, top, right, bottom


def map_point(edit: PhotoEdit, u: float, v: float) -> Point:
    """An upright-picture point in displayed-picture fractions (may be outside 0–1 if cropped away)."""
    u, v = _turn(edit.turns, u, v)
    c = edit.crop
    if c is None:
        return u, v
    return (u - c.x) / c.w, (v - c.y) / c.h


def map_box(edit: PhotoEdit, box: Box) -> Box | None:
    """An upright-picture box in displayed fractions, clipped to the crop; None when cropped away."""
    x, y, w, h = _turn_box(edit.turns, *box)
    c = edit.crop
    if c is not None:
        x, y, w, h = (x - c.x) / c.w, (y - c.y) / c.h, w / c.w, h / c.h
    left, top, right, bottom = max(x, 0.0), max(y, 0.0), min(x + w, 1.0), min(y + h, 1.0)
    if right <= left or bottom <= top:
        return None
    return left, top, right - left, bottom - top


def affine(edit: PhotoEdit) -> tuple[float, float, float, float, float, float]:
    """``(m11, m12, m21, m22, dx, dy)``: upright fractions → displayed fractions, as in
    ``QTransform(m11, m12, m21, m22, dx, dy)`` (x' = m11·u + m21·v + dx, y' = m12·u + m22·v + dy)."""
    ox, oy = map_point(edit, 0.0, 0.0)
    ux, uy = map_point(edit, 1.0, 0.0)
    vx, vy = map_point(edit, 0.0, 1.0)
    return ux - ox, uy - oy, vx - ox, vy - oy, ox, oy


def stored_crop(edit: PhotoEdit, orientation: int) -> tuple[float, float, float, float, int]:
    """The crop in the stored image's frame (left, top, right, bottom fractions) and the
    orientation that shows the stored image as displayed before the crop (EXIF ⊕ turns), for an
    XMP sidecar (research R3)."""
    def shown(u: float, v: float) -> Point:
        a, b = orient_point(orientation, u, v)
        return _turn(edit.turns, a, b)

    probe = ((0.2, 0.1), (0.7, 0.3), (0.4, 0.9))
    combined = next(o for o in range(1, 9)
                    if all(_near(orient_point(o, u, v), shown(u, v)) for u, v in probe))
    c = edit.crop or CropRect(0.0, 0.0, 1.0, 1.0)
    inverse = next(o for o in range(1, 9)
                   if all(_near(orient_point(combined, *orient_point(o, u, v)), (u, v)) for u, v in probe))
    pts = [orient_point(inverse, u, v) for u, v in
           ((c.x, c.y), (c.x + c.w, c.y), (c.x, c.y + c.h), (c.x + c.w, c.y + c.h))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys), combined


def _near(a: Point, b: Point) -> bool:
    return abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9


def constrain(box: Box, ratio: float | None, width: int, height: int, min_px: int) -> CropRect:
    """Keep ``ratio`` (displayed width / height in pixels of a ``width`` × ``height`` turned
    picture; None = free), the minimum size and the picture's bounds. The rectangle keeps its
    centre where possible and shrinks to fit."""
    bx, by, bw, bh = box
    w_px, h_px = max(abs(bw), 1e-9) * width, max(abs(bh), 1e-9) * height
    if ratio:
        if w_px / h_px > ratio:
            w_px = h_px * ratio
        else:
            h_px = w_px / ratio
        scale = min(1.0, width / w_px, height / h_px)
        w_px, h_px = w_px * scale, h_px * scale
    lo = min(min_px, width, height)
    if w_px < lo or h_px < lo:
        grow = max(lo / w_px, lo / h_px)
        w_px, h_px = min(w_px * grow, width), min(h_px * grow, height)
    w, h = w_px / width, h_px / height
    cx, cy = bx + bw / 2, by + bh / 2
    x = min(max(cx - w / 2, 0.0), 1.0 - w)
    y = min(max(cy - h / 2, 0.0), 1.0 - h)
    return _rect(x, y, w, h)
