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
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPaintEvent, QPen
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
    rgb = img.convertToFormat(QImage.Format.Format_RGB888)
    w, h = rgb.width(), rgb.height()
    arr = np.frombuffer(rgb.constBits(), dtype=np.uint8, count=rgb.bytesPerLine() * h)
    arr = arr.reshape(h, rgb.bytesPerLine())[:, :w * 3].reshape(h, w, 3)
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
        self.setMinimumHeight(70)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(86)

    def set_data(self, data: Histogram | None) -> None:
        if data is self.data:
            return
        self.data = data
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
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.fillRect(rect, QColor(theme.BG))
        p.setPen(QPen(QColor(theme.BORDER), 1))
        for q in (0.25, 0.5, 0.75):
            x = rect.left() + rect.width() * q
            p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
        d = self.data
        if d is None:
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "—")
            p.end()
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setPen(Qt.PenStyle.NoPen)
        for values, colour in ((d.red, QColor(200, 60, 60, 150)), (d.green, QColor(60, 180, 80, 150)),
                               (d.blue, QColor(70, 110, 230, 150))):
            p.setBrush(colour)
            p.drawPath(self._path(values, rect))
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
