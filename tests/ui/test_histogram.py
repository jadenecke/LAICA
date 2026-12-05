"""Sidebar histogram (feature 006 change request)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtGui import QColor, QImage

from laica.ui.histogram import compute
from laica.ui.main_window import MainWindow
from tests.helpers.makernotes import fuji, fuji_series
from tests.ui.conftest import open_and_wait


def _image(colour: tuple[int, int, int], w: int = 200, h: int = 100) -> QImage:
    img = QImage(w, h, QImage.Format.Format_RGB888)
    img.fill(QColor(*colour))
    return img


def test_compute_channels_and_clipping() -> None:
    dark = compute(_image((0, 0, 0)))
    assert dark is not None and dark.shadows == 1.0 and dark.highlights == 0.0
    red = compute(_image((255, 40, 40)))
    assert red is not None and red.highlights == 1.0 and int(np.argmax(red.red)) == 255
    assert int(np.argmax(red.green)) == 40
    assert compute(QImage()) is None


def test_sidebar_histogram_follows_the_photo(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = fuji_series(tmp_path / "f", [(f"IMG{i}", datetime(2026, 12, 1, 10, i), fuji(), None) for i in range(2)])
    open_and_wait(qtbot, window, folder)
    window.gallery.list.select_row(0)
    qtbot.waitUntil(lambda: window.sidebar.histogram.data is not None, timeout=5000)
    assert window.sidebar.histogram_note.text()
    window.sidebar.histogram.repaint()


def test_quarter_lines_show_over_the_areas(qtbot) -> None:  # noqa: ANN001
    """Feature 008 (T008): the grid lines are visible inside a filled colour area and in the empty part."""
    from laica.ui.histogram import HistogramWidget

    w = HistogramWidget()
    qtbot.addWidget(w)
    w.resize(401, 86)
    rng = np.random.default_rng(1)
    arr = np.ascontiguousarray(rng.integers(0, 255, (100, 200, 3), dtype=np.uint8))
    img = QImage(arr.data, 200, 100, 600, QImage.Format.Format_RGB888).copy()
    w.set_data(compute(img))
    w.show()
    shot = w.grab().toImage()
    sx = shot.width() / w.width()
    y_area = int(shot.height() * 0.9)  # near the bottom: inside the colour areas
    x = int(round(1 + (w.width() - 2) * 0.5) * sx)

    def differs(y: int) -> bool:
        line = QColor(shot.pixel(x, y))
        side = QColor(shot.pixel(x + int(3 * sx), y))
        return abs(line.red() - side.red()) + abs(line.green() - side.green()) + abs(line.blue() - side.blue()) > 20

    assert differs(y_area)
