"""Sharpness mask in the large view and the comparison view (feature 006 US6, T033)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.ui.main_window import LOUPE_PAGE, MainWindow
from tests.helpers import quality_images as q
from tests.helpers.makernotes import fuji, fuji_series
from tests.ui.conftest import open_and_wait, press

SHIFT = Qt.KeyboardModifier.ShiftModifier
T0 = datetime(2026, 12, 1, 14, 0, 0)


def _folder(tmp_path: Path, image) -> Path:  # noqa: ANN001
    return fuji_series(tmp_path / "f", [(f"IMG{i:03d}", T0 + timedelta(minutes=i), fuji(), None) for i in range(3)],
                       image=q.to_pil(image))


def _wait_mask(qtbot, window: MainWindow, key: str) -> None:  # noqa: ANN001
    qtbot.waitUntil(lambda: window._mask_image(key) is not None, timeout=10000)  # noqa: SLF001


def test_mask_in_the_large_view(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    img = q.sharp_area(q.sharp_texture(), (0.35, 0.3, 0.3, 0.4))  # sharp subject, soft background
    folder = _folder(tmp_path, img)
    open_and_wait(qtbot, window, folder)
    window.gallery.list.select_row(0)
    window.open_loupe()
    assert window.stack.currentIndex() == LOUPE_PAGE
    key = window.loupe.key
    assert key is not None
    press(qtbot, window, Qt.Key.Key_S, SHIFT)
    assert window.loupe.show_mask and window.store.get_bool("view.sharpness_mask")
    _wait_mask(qtbot, window, key)
    mask = window._mask_image(key)  # noqa: SLF001
    assert mask is not None
    w, h = mask.width(), mask.height()
    assert abs(w / h - img.shape[1] / img.shape[0]) < 0.01  # the photo's shape: drawn into its rectangle
    def mean_alpha(x0: float, y0: float, x1: float, y1: float) -> float:
        pts = [(int(x * w), int(y * h)) for x in (x0 + (x1 - x0) * i / 20 for i in range(21))
               for y in (y0 + (y1 - y0) * j / 20 for j in range(21))]
        return sum(mask.pixelColor(px, py).alpha() for px, py in pts) / len(pts)

    assert mean_alpha(0.4, 0.35, 0.6, 0.65) > 25  # the sharp subject's edges
    assert mean_alpha(0.02, 0.02, 0.25, 0.25) < 3  # the soft background
    assert window._mask_note(key) is None  # noqa: SLF001
    window.loupe.repaint()
    window.loupe_step(+1)  # the mask follows to the next photo
    nxt = window.loupe.key
    assert nxt is not None and nxt != key
    _wait_mask(qtbot, window, nxt)
    press(qtbot, window, Qt.Key.Key_S, SHIFT)
    assert not window.loupe.show_mask and not window.store.get_bool("view.sharpness_mask")
    assert sorted(p.name for p in folder.iterdir()) == ["IMG000.JPG", "IMG001.JPG", "IMG002.JPG"]  # nothing written


def test_no_sharp_areas_note(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = _folder(tmp_path, q.blurred(q.sharp_texture(), 10))
    open_and_wait(qtbot, window, folder)
    window.gallery.list.select_row(0)
    window.open_loupe()
    press(qtbot, window, Qt.Key.Key_S, SHIFT)
    key = window.loupe.key
    assert key is not None
    _wait_mask(qtbot, window, key)
    assert window._mask_note(key) == "No sharp areas found"  # noqa: SLF001


def test_mask_in_the_comparison_view(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = _folder(tmp_path, q.sharp_texture())
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.grouping is not None, timeout=10000)  # the comparison needs the groups
    window.gallery.list.select_all() if hasattr(window.gallery.list, "select_all") else window.gallery.list.selectAll()
    window.open_compare()
    QApplication.processEvents()
    keys = window.compare.shown_keys()
    assert len(keys) >= 2
    press(qtbot, window, Qt.Key.Key_S, SHIFT)
    assert window.compare.show_mask
    for k in keys:
        _wait_mask(qtbot, window, k)
    window.compare.repaint()
