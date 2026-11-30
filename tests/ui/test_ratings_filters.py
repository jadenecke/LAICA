"""Ratings and filters in the UI (T074): FR-012, FR-019 (quickstart V8, V9)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.models import Mark
from laica.ui.main_window import LOUPE_PAGE, MainWindow
from tests.ui.conftest import open_and_wait, press

MOD = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
KEYPAD = Qt.KeyboardModifier.KeypadModifier


def _start(qtbot, window: MainWindow, folder: Path) -> list[str]:  # noqa: ANN001
    open_and_wait(qtbot, window, folder)
    window.gallery.list.setFocus()
    window.gallery.list.select_row(0)
    return [k for k in (window.proxy.key_at(r) for r in range(window.proxy.rowCount())) if k]


def test_number_keys_rate_without_advancing(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _start(qtbot, window, sample_folder)
    press(qtbot, window, Qt.Key.Key_4)
    assert window.model.item(keys[0]).rating == 4
    assert window.gallery.list.current_key() == keys[0]  # no auto-advance after rating
    press(qtbot, window, Qt.Key.Key_2, KEYPAD)  # numpad works too
    assert window.model.item(keys[0]).rating == 2
    press(qtbot, window, Qt.Key.Key_0)
    assert window.model.item(keys[0]).rating == 0
    assert window.store.stored_marks(sample_folder)[keys[0]] == (Mark.NONE, 0)


def test_rating_keeps_mark_and_vice_versa(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _start(qtbot, window, sample_folder)
    press(qtbot, window, Qt.Key.Key_5)
    press(qtbot, window, Qt.Key.Key_P)
    it = window.model.item(keys[0])
    assert (it.mark, it.rating) == (Mark.KEEP, 5)


def test_rating_in_large_view(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _start(qtbot, window, sample_folder)
    press(qtbot, window, Qt.Key.Key_Return)
    assert window.stack.currentIndex() == LOUPE_PAGE
    press(qtbot, window, Qt.Key.Key_3)
    assert window.model.item(keys[0]).rating == 3
    assert window.loupe.key == keys[0]


def test_filters_combine_and_clear(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _start(qtbot, window, sample_folder)
    window.store.set_setting("auto_advance", "false")
    lst = window.gallery.list
    for row, (mark_key, rating_key) in enumerate([(Qt.Key.Key_X, Qt.Key.Key_3), (Qt.Key.Key_X, Qt.Key.Key_1),
                                                  (Qt.Key.Key_P, Qt.Key.Key_5)]):
        lst.select_row(row)
        press(qtbot, window, mark_key)
        press(qtbot, window, rating_key)
    total = window.proxy.rowCount()
    press(qtbot, window, Qt.Key.Key_2, MOD)  # rejected only
    assert window.proxy.visible_keys() == keys[:2]
    press(qtbot, window, Qt.Key.Key_3, SHIFT)  # and at least 3 stars
    assert window.proxy.visible_keys() == [keys[0]]
    text = window.sidebar.filter_label.text()
    assert "Rejected" in text and "3" in text and not window.sidebar.filter_box.isHidden()
    press(qtbot, window, Qt.Key.Key_1, MOD)  # kept only (rating filter stays)
    assert window.proxy.visible_keys() == [keys[2]]
    press(qtbot, window, Qt.Key.Key_0, SHIFT)  # clear rating filter
    press(qtbot, window, Qt.Key.Key_3, MOD)  # unmarked only
    assert len(window.proxy.visible_keys()) == total - 3
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.proxy.rowCount() == total
    assert "All photos" in window.sidebar.filter_label.text()  # feature 003: the section stays


def test_select_all_respects_filter(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _start(qtbot, window, sample_folder)
    window.store.set_setting("auto_advance", "false")
    press(qtbot, window, Qt.Key.Key_P)
    press(qtbot, window, Qt.Key.Key_1, MOD)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_A, MOD)
    assert window.gallery.list.selected_keys() == [keys[0]]


def test_marking_hidden_item_moves_on(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _start(qtbot, window, sample_folder)
    press(qtbot, window, Qt.Key.Key_3, MOD)  # unmarked only
    window.gallery.list.select_row(0)
    press(qtbot, window, Qt.Key.Key_P)  # item leaves the filter; selection moves to the next one
    assert window.gallery.list.current_key() == keys[1]
    assert keys[0] not in window.proxy.visible_keys()
