"""Histogram of the current photo for the sidebar (feature 006 change request).

Computed from the image already in memory (the gallery thumbnail, or the large view's preview),
never from the file: a few milliseconds on the GUI thread. Shows red, green and blue (blended)
with the brightness outline on top, and how much of the photo is clipped at either end.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from laica.ui import theme

MAX_PIXELS = 400_000  # larger images are sampled


@dataclass(frozen=True)
class Histogram:
    red: NDArray[np.float64]  # 256 bins each, normalised to the tallest bin of all channels
    green: NDArray[np.float64]
    blue: NDArray[np.float64]
    luma: NDArray[np.float64]
    shadows: float  # share of pixels at 0–2 (all channels)
    highlights: float  # share of pixels with any channel at 253–255


def compute(img: QImage) -> Histogram | None:
    if img.isNull() or img.width() == 0 or img.height() == 0:
        return None
    if img.width() * img.height() > MAX_PIXELS:
        # Sample first (nearest neighbour, cheap), then convert: converting a 24 MP preview of the
        # large view cost ~40 ms per photo on the GUI thread (feature 008).
        f = (MAX_PIXELS / (img.width() * img.height())) ** 0.5
        img = img.scaled(max(1, int(img.width() * f)), max(1, int(img.height() * f)),
                         Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    rgb = img.convertToFormat(QImage.Format.Format_RGB888)
    w, h = rgb.width(), rgb.height()
    flat = np.frombuffer(rgb.constBits(), dtype=np.uint8, count=rgb.bytesPerLine() * h)
    arr = flat.reshape(h, rgb.bytesPerLine())[:, :w * 3].reshape(h, w, 3)
    step = max(1, int(np.sqrt(w * h / MAX_PIXELS)))
    px = arr[::step, ::step].reshape(-1, 3)
    if not len(px):
        return None
    r, g, b = (np.bincount(px[:, i], minlength=256).astype(np.float64) for i in range(3))
    luma = (px @ np.array([77, 150, 29], dtype=np.uint32)) >> 8
    lum = np.bincount(luma.astype(np.int64), minlength=256)[:256].astype(np.float64)
    # The tallest bins at the very ends would flatten everything else: scale to the 2nd-99th bins.
    top = max(float(c[1:255].max()) for c in (r, g, b, lum)) or 1.0
    n = float(len(px))
    shadows = float((px.max(axis=1) <= 2).sum()) / n
    highlights = float((px.max(axis=1) >= 253).sum()) / n
    return Histogram(r / top, g / top, b / top, lum / top, shadows, highlights)


class HistogramWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("histogram")
        self.data: Histogram | None = None
        self._version = 0  # bumped with every new data
        self._cache: tuple[int, tuple[int, int], float] | None = None  # (version, size, dpr) of _pixmap
        self._pixmap: QPixmap | None = None
        self.setMinimumHeight(70)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(86)

    def set_data(self, data: Histogram | None) -> None:
        if data is self.data:
            return
        self.data = data
        self._version += 1
        self.update()

    def _path(self, values: NDArray[np.float64], rect: QRectF) -> QPainterPath:
        path = QPainterPath()
        path.moveTo(rect.left(), rect.bottom())
        for i, v in enumerate(values):
            x = rect.left() + rect.width() * i / 255
            path.lineTo(x, rect.bottom() - rect.height() * min(1.0, float(v)))
        path.lineTo(rect.right(), rect.bottom())
        path.closeSubpath()
        return path

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """Drawn once per photo and size into a pixmap (the antialiased paths cost ~50 ms; the
        sidebar repaints often while browsing)."""
        dpr = self.devicePixelRatioF()
        key = (self._version, (self.width(), self.height()), dpr)
        if self._pixmap is None or self._cache != key:
            pm = QPixmap(max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor(0, 0, 0, 0))
            self._render(QPainter(pm))
            self._pixmap, self._cache = pm, key
        p = QPainter(self)
        p.drawPixmap(0, 0, self._pixmap)
        p.end()

    @staticmethod
    def _areas(d: Histogram, w: int, h: int) -> QImage:
        """The red, green and blue areas, added together (like light), as an image — NumPy instead of
        three antialiased paths with additive blending, which cost tens of ms per photo."""
        cols = np.linspace(0, 255, w)
        rows = np.arange(h, dtype=np.float64)[:, None]
        img = np.zeros((h, w, 3), dtype=np.float64)
        for values, colour in ((d.red, (200, 60, 60)), (d.green, (60, 180, 80)), (d.blue, (70, 110, 230))):
            heights = np.minimum(1.0, np.interp(cols, np.arange(256), values)) * h
            inside = rows >= (h - heights)[None, :]
            img += inside[:, :, None] * (np.array(colour, dtype=np.float64) * 150 / 255)
        bg = QColor(theme.BG)
        base = np.array([bg.red(), bg.green(), bg.blue()], dtype=np.float64)
        rgb = np.clip(base + img, 0, 255).astype(np.uint8)
        rgba = np.dstack([rgb, np.where(img.sum(axis=2) > 0, 255, 0).astype(np.uint8)])
        out = QImage(np.ascontiguousarray(rgba).data, w, h, 4 * w, QImage.Format.Format_RGBA8888)
        return out.copy()  # owns its pixels

    @staticmethod
    def _grid(p: QPainter, rect: QRectF, colour: QColor) -> None:
        p.setPen(QPen(colour, 1))
        for q in (0.25, 0.5, 0.75):
            x = round(rect.left() + rect.width() * q) + 0.5
            p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))

    def _render(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.fillRect(rect, QColor(theme.BG))
        d = self.data
        if d is None:
            self._grid(p, rect, QColor(theme.BORDER))
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "—")
            p.end()
            return
        p.drawImage(rect, self._areas(d, max(1, int(rect.width() * p.device().devicePixelRatioF())),
                                      max(1, int(rect.height() * p.device().devicePixelRatioF()))))
        self._grid(p, rect, QColor(theme.BORDER))  # drawn over the areas, so they stay visible
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(230, 230, 230, 200), 1.2))
        p.drawPath(self._path(d.luma, rect))
        # Clipping warnings at the ends.
        if d.shadows >= 0.005:
            p.fillRect(QRectF(rect.left(), rect.top(), 3, rect.height()), QColor(theme.ACCENT))
        if d.highlights >= 0.005:
            p.fillRect(QRectF(rect.right() - 3, rect.top(), 3, rect.height()), QColor(theme.REJECT))
        p.end()
