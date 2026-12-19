"""Showing photo edits (feature 017, contracts/edits-display.md).

Previews and thumbnails stay unedited (the analyses read them); views turn and crop them when
they draw. Overlays given in upright-picture fractions are mapped with ``overlay_transform``.
"""

from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QImage, QTransform

from laica.core import edits
from laica.core.models import PhotoEdit

_CACHE_ITEMS = 24  # edited large previews (a few views' worth; thumbnails are cached as pixmaps)
_cache: OrderedDict[tuple[int, PhotoEdit], QImage] = OrderedDict()


def edited_image(img: QImage, edit: PhotoEdit) -> QImage:
    """``img`` (the upright picture) turned and cropped as ``edit`` says."""
    if edit.is_none or img.isNull():
        return img
    key = (int(img.cacheKey()), edit)
    hit = _cache.get(key)
    if hit is not None:
        _cache.move_to_end(key)
        return hit
    out = img
    if edit.turns:
        out = out.transformed(QTransform().rotate(90 * edit.turns))
    if edit.crop is not None:
        left, top, right, bottom = edits.crop_pixels(edit, out.width(), out.height())
        out = out.copy(QRect(left, top, right - left, bottom - top))
    _cache[key] = out
    while len(_cache) > _CACHE_ITEMS:
        _cache.popitem(last=False)
    return out


def overlay_transform(edit: PhotoEdit, rect: QRectF) -> QTransform:
    """Upright-picture fractions → widget coordinates, for a displayed picture drawn into ``rect``."""
    m11, m12, m21, m22, dx, dy = edits.affine(edit)
    frac = QTransform(m11, m12, m21, m22, dx, dy)
    return frac * QTransform(rect.width(), 0, 0, rect.height(), rect.x(), rect.y())


def map_rect(edit: PhotoEdit, rect: QRectF, box: tuple[float, float, float, float]) -> QRectF | None:
    """An upright-picture box (fractions) as a widget rectangle; None when cropped away."""
    mapped = edits.map_box(edit, box)
    if mapped is None:
        return None
    x, y, w, h = mapped
    return QRectF(rect.x() + x * rect.width(), rect.y() + y * rect.height(), w * rect.width(), h * rect.height())
