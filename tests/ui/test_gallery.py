"""Gallery (T032): open a folder, badges, resize, navigation, placeholders (quickstart V1–V3)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.models import PairType, PreviewState, SortOrder
from laica.core.session_store import SessionStore
from laica.ui.main_window import GALLERY_PAGE, MainWindow
from laica.ui.shortcuts import ActionRegistry
from tests.helpers.files import touch_files
from tests.ui.conftest import open_and_wait, press


def test_open_folder_groups_items(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    items = window.model.items
    # 6 pairs + 2 RAW-only + 2 JPEG-only + small-preview + CORRUPT; notes.txt ignored.
    assert len(items) == 12
    types = {it.base_key: it.pair_type for it in items}
    assert types["img_1000"] is PairType.JPEG_RAW
    assert types["img_1006"] is PairType.RAW_ONLY
    assert types["img_1008"] is PairType.JPEG_ONLY
    assert "notes" not in types
    assert window.stack.currentIndex() == GALLERY_PAGE


def test_corrupt_file_shows_placeholder(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    qtbot.waitUntil(lambda: window.model.item("corrupt").preview_state is PreviewState.ERROR, timeout=5000)
    assert "corrupt" not in window.model.thumbs


def test_thumbnails_load(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    qtbot.waitUntil(lambda: "img_1000" in window.model.thumbs, timeout=5000)


def test_ordered_by_capture_time(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    assert window.session is not None and window.session.sort_order is SortOrder.CAPTURE_TIME
    times = [it.capture_time for it in window.model.items if not it.capture_time_is_fallback]
    assert times == sorted(times)


def test_resize_with_keys_persists(qtbot, window: MainWindow, sample_folder: Path, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    start = window.gallery.thumb_size
    press(qtbot, window, Qt.Key.Key_Plus)
    press(qtbot, window, Qt.Key.Key_Equal)
    assert window.gallery.thumb_size == start + 64
    press(qtbot, window, Qt.Key.Key_Minus)
    assert window.gallery.thumb_size == start + 32
    assert window.store.get_int("thumbnail_size") == start + 32
    # A new window on the same store starts at the remembered size.
    w2 = MainWindow(window.store, ActionRegistry())
    qtbot.addWidget(w2)
    assert w2.gallery.thumb_size == start + 32


def test_slider_resizes(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.gallery.size_slider.setValue(320)
    assert window.gallery.thumb_size == 320
    assert window.gallery.list.gridSize().width() == window.gallery.delegate.cell_size().width()


def test_navigation_keys(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    lst = window.gallery.list
    lst.setFocus()
    lst.select_row(0)
    press(qtbot, window, Qt.Key.Key_Right)
    assert lst.currentIndex().row() == 1
    press(qtbot, window, Qt.Key.Key_End)
    assert lst.currentIndex().row() == window.proxy.rowCount() - 1
    press(qtbot, window, Qt.Key.Key_Home)
    assert lst.currentIndex().row() == 0


def test_last_selection_restored(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.gallery.list.select_row(3)
    key = window.gallery.list.current_key()
    window._save_view_state()
    open_and_wait(qtbot, window, sample_folder)
    assert window.gallery.list.current_key() == key


def test_empty_folder_message(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    empty = tmp_path / "empty"
    touch_files(empty, ["readme.txt"])
    open_and_wait(qtbot, window, empty)
    assert "No supported images" in window.empty_label.text()


def test_unavailable_folder_message(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    window.open_folder(tmp_path / "nope")
    qtbot.waitUntil(lambda: "not available" in window.empty_label.text(), timeout=5000)


def test_store_independent_windows(tmp_path: Path) -> None:
    # Sanity check for the fixture wiring: a fresh store starts with defaults.
    s = SessionStore(tmp_path / "x.sqlite3")
    assert s.get_int("thumbnail_size") == 192
    s.close()
