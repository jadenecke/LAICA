"""Gallery (T032): open a folder, badges, resize, navigation, placeholders (quickstart V1–V3)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.models import PairType, PreviewState, SortOrder
from laica.core.session_store import SessionStore
from laica.ui.gallery_model import GroupRole, ItemRole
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
    # Each photo's slot is one cell high and at least as wide as its cell (plus its share of the gaps).
    lst, delegate = window.gallery.list, window.gallery.delegate
    cell = delegate.cell_size()
    for r in range(window.proxy.rowCount()):
        rect = lst.visualRect(window.proxy.index(r, 0))
        assert rect.height() == cell.height()
        assert delegate.cell_width(window.proxy.index(r, 0).data(ItemRole)) <= rect.width() < 2 * cell.width()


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


# -- feature 002: pinch and Mod+wheel resize thumbnails (US2, FR-018; T020) -----------------


def _gallery_wheel(window: MainWindow, notches: float, mods: Qt.KeyboardModifier) -> None:
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent

    vp = window.gallery.list.viewport()
    pos = QPointF(vp.width() / 2, vp.height() / 2)
    ev = QWheelEvent(pos, vp.mapToGlobal(pos), QPoint(), QPoint(0, int(120 * notches)),
                     Qt.MouseButton.NoButton, mods, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(vp, ev)


def _gallery_pinch(window: MainWindow, value: float) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QNativeGestureEvent, QPointingDevice

    vp = window.gallery.list.viewport()
    pos = QPointF(vp.width() / 2, vp.height() / 2)
    ev = QNativeGestureEvent(Qt.NativeGestureType.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(),
                             2, pos, pos, vp.mapToGlobal(pos), value, QPointF(), 0)
    QApplication.sendEvent(vp, ev)


def test_mod_wheel_and_pinch_resize(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    g = window.gallery
    g.set_thumb_size(200)
    _gallery_wheel(window, 1, Qt.KeyboardModifier.ControlModifier)
    g.flush_zoom()
    assert 200 < g.thumb_size < 260  # about ×1.19 per notch
    size = g.thumb_size
    _gallery_pinch(window, -0.2)
    g.flush_zoom()
    assert g.thumb_size < size
    for _ in range(50):
        _gallery_pinch(window, 0.5)
        g.flush_zoom()
    assert g.thumb_size == 512
    qtbot.waitUntil(lambda: window.store.get_int("thumbnail_size") == 512, timeout=2000)


def test_mod_wheel_keeps_selection_visible(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    lst = window.gallery.list
    lst.select_row(window.proxy.rowCount() - 1)
    for _ in range(6):
        _gallery_wheel(window, 1, Qt.KeyboardModifier.ControlModifier)
        window.gallery.flush_zoom()
    QApplication.processEvents()
    assert lst.viewport().rect().intersects(lst.visualRect(lst.currentIndex()))


def test_plain_wheel_scrolls(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.gallery.set_thumb_size(512)
    size = window.gallery.thumb_size
    _gallery_wheel(window, -3, Qt.KeyboardModifier.NoModifier)
    window.gallery.flush_zoom()
    assert window.gallery.thumb_size == size


def test_portrait_photos_get_narrow_cells_and_the_same_gap(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    from tests.helpers.raw_fixtures import ExifInfo, write_jpeg

    folder = tmp_path / "mixed"
    folder.mkdir()
    for i in range(12):
        if i % 3 != 1:
            write_jpeg(folder / f"P{i:03d}.JPG", 64, 48)
        elif i % 2:  # as a camera writes a portrait: landscape pixels, turned by the EXIF orientation
            write_jpeg(folder / f"P{i:03d}.JPG", 64, 48, exif=ExifInfo(orientation=6))
        else:  # portrait pixels
            write_jpeg(folder / f"P{i:03d}.JPG", 48, 64)
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.metadata_settled, timeout=5000)
    lst, delegate = window.gallery.list, window.gallery.delegate
    delegate.box_ratio = 1.0
    window.gallery.set_thumb_size(160)
    lst.doItemsLayout()
    items = [window.proxy.index(r, 0) for r in range(window.proxy.rowCount())]
    cells = {i.data(ItemRole).base_key: delegate.cell_width(i.data(ItemRole)) for i in items}
    portrait = [k for k in cells if int(k[1:]) % 3 == 1]
    landscape = [k for k in cells if k not in portrait]
    assert all(cells[k] < cells[landscape[0]] for k in portrait)
    # Within a line every photo has the same extra space, so all gaps between photos are equal.
    # (A group boundary in the gallery with bands adds its own gap, so only neighbours in the same
    # group are compared.)
    by_line: dict[int, list[tuple[int, int, object]]] = {}
    for i in items:
        rect = lst.visualRect(i)
        cell = delegate.cell_width(i.data(ItemRole))
        left = rect.left() + (rect.width() - cell) // 2
        group = getattr(i.data(GroupRole), "group_id", None)
        by_line.setdefault(rect.top(), []).append((left, left + cell, group))
    for line in by_line.values():
        line.sort(key=lambda c: c[0])
        gaps = [b[0] - a[1] for a, b in zip(line, line[1:], strict=False) if a[2] == b[2]]
        assert not gaps or max(gaps) - min(gaps) <= 2


def test_flow_slots_justify_full_lines_and_keep_the_gap_on_the_last() -> None:
    from laica.ui.gallery_view import flow_slots

    cells = [100, 60, 100, 100, 60, 100]
    slots = flow_slots(cells, [""] * 6, 300, nominal=10)
    assert [s.line for s in slots] == [0, 0, 0, 1, 1, 1]  # 260 per line fits, a fourth does not
    assert slots[0].x == 0 and slots[2].x + slots[2].width == 300  # a full line fills the width
    extras = {slots[i].width - cells[i] for i in range(3)}
    assert max(extras) - min(extras) <= 1  # the same extra for wide and narrow cells
    # The last line keeps the extra of the line before instead of spreading out.
    assert all(abs((slots[i].width - cells[i]) - (slots[0].width - cells[0])) <= 1 for i in range(3, 6))
    # Group gallery: each group starts a line; the band gap sits between groups in a line.
    rows = flow_slots([100] * 4, ["a", "a", "b", "b"], 1000, group_lines=True)
    assert [s.line for s in rows] == [0, 0, 1, 1]
    bands = flow_slots([100] * 4, ["a", "a", "b", "b"], 1000, boundary_gap=20)
    assert bands[2].x - (bands[1].x + bands[1].width) == 20
