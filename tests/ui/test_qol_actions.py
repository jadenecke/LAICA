"""Quality-of-life actions (feature 002 US3, US5–US7)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.models import Mark
from laica.ui.main_window import LOUPE_PAGE, MainWindow
from tests.ui.conftest import open_and_wait, press

SHIFT = Qt.KeyboardModifier.ShiftModifier


def _mark(window: MainWindow, rows: list[int], mark: Mark) -> None:
    from laica.core.history import mark_change

    assert window.session is not None and window.history is not None
    keys = [window.proxy.key_at(r) for r in rows]
    window.history.apply(mark_change(window.session, [k for k in keys if k], mark))


# -- US3: next / previous unmarked (T031) -------------------------------------------------


def test_next_unmarked_in_gallery(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    n = window.proxy.rowCount()
    _mark(window, [r for r in range(n) if r not in (2, 5)], Mark.KEEP)
    lst = window.gallery.list
    lst.select_row(0)
    press(qtbot, window, Qt.Key.Key_N)
    assert lst.currentIndex().row() == 2
    press(qtbot, window, Qt.Key.Key_N)
    assert lst.currentIndex().row() == 5
    press(qtbot, window, Qt.Key.Key_N)
    assert lst.currentIndex().row() == 2  # wraps
    press(qtbot, window, Qt.Key.Key_N, SHIFT)
    assert lst.currentIndex().row() == 5


def test_next_unmarked_in_large_view_keeps_zoom(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    n = window.proxy.rowCount()
    _mark(window, [r for r in range(n) if r != 4], Mark.REJECT)
    window.gallery.list.select_row(0)
    window.open_loupe()
    assert window.stack.currentIndex() == LOUPE_PAGE
    window.loupe.set_scale(1.0)
    scale = window.loupe.state.scale
    press(qtbot, window, Qt.Key.Key_N)
    assert window.loupe.key == window.proxy.key_at(4)
    assert window.loupe.state.scale == scale


def test_none_left_shows_message(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    n = window.proxy.rowCount()
    _mark(window, [0, 1], Mark.KEEP)
    window.set_mark_filter(Mark.KEEP)  # only kept photos are shown: none unmarked
    lst = window.gallery.list
    lst.select_row(1)
    press(qtbot, window, Qt.Key.Key_N)
    assert lst.currentIndex().row() == 1
    assert "No unmarked photos left" in window.statusBar().currentMessage()
    assert n > 2
