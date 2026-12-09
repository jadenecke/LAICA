"""Auto-advance skips decided photos (feature 009, T026, research R6, spec US4)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.history import mark_change, rating_change
from laica.core.models import Mark
from laica.ui.main_window import MainWindow
from tests.ui.conftest import open_and_wait, press


def _keys(window: MainWindow) -> list[str]:
    return [window.proxy.key_at(r) or "" for r in range(window.proxy.rowCount())]


def _set(window: MainWindow, keys: list[str], mark: Mark) -> None:
    assert window.session is not None and window.history is not None
    window.history.apply(mark_change(window.session, keys, mark))


def _open(qtbot, window: MainWindow, folder: Path) -> list[str]:  # noqa: ANN001
    open_and_wait(qtbot, window, folder)
    window.gallery.list.setFocus()
    window.gallery.list.select_row(0)
    return _keys(window)


def test_skips_kept_and_rejected_photos(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    _set(window, [keys[1]], Mark.KEEP)
    _set(window, [keys[2]], Mark.REJECT)
    window.gallery.list.select_row(0)
    press(qtbot, window, Qt.Key.Key_P)
    assert window.gallery.list.current_key() == keys[3]


def test_stars_do_not_count_as_a_decision(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    assert window.session is not None and window.history is not None
    window.history.apply(rating_change(window.session, [keys[1]], 4))
    window.gallery.list.select_row(0)
    press(qtbot, window, Qt.Key.Key_X)
    assert window.gallery.list.current_key() == keys[1]


def test_wraps_to_an_earlier_undecided_photo(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    _set(window, keys[2:], Mark.KEEP)
    window.gallery.list.select_row(1)
    press(qtbot, window, Qt.Key.Key_P)
    assert window.gallery.list.current_key() == keys[0]


def test_all_decided_stays_and_says_so(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    _set(window, keys[1:], Mark.REJECT)
    window.gallery.list.select_row(0)
    press(qtbot, window, Qt.Key.Key_P)
    assert window.gallery.list.current_key() == keys[0]
    assert "All photos are decided" in window.statusBar().currentMessage()


def test_large_view(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    _set(window, [keys[1], keys[2]], Mark.KEEP)
    window.gallery.list.select_row(0)
    window.open_loupe()
    assert window.loupe.key == keys[0]
    press(qtbot, window, Qt.Key.Key_X)
    assert window.loupe.key == keys[3]


def test_off_does_not_move(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    window.store.set_setting("auto_advance", "false")
    press(qtbot, window, Qt.Key.Key_P)
    assert window.gallery.list.current_key() == keys[0]


def test_only_shown_rows_count_with_a_filter(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    _set(window, [keys[1]], Mark.KEEP)
    window.set_mark_filter(Mark.NONE)  # unmarked only: the kept photo is hidden
    qtbot.waitUntil(lambda: keys[1] not in _keys(window))
    window.gallery.list.select_row(0)
    shown = _keys(window)
    press(qtbot, window, Qt.Key.Key_P)  # the kept photo leaves the filter
    assert window.gallery.list.current_key() == shown[1]
