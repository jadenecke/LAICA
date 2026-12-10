"""Comparison grid (feature 003 US3): keys (T034) and pointer input (T035).

contracts/keyboard-shortcuts.md (context C), contracts/pointer-input.md, data-model.md
ComparisonSession, spec clarifications (remove = reject; Enter keeps the remaining photos).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QNativeGestureEvent, QPointingDevice, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from laica.core.models import Mark
from laica.ui.compare_view import CompareView, Source
from laica.ui.main_window import COMPARE_PAGE, GALLERY_PAGE, MainWindow
from tests.helpers import scenes
from tests.ui.conftest import press
from tests.ui.test_groups import open_grouped

NO_MOD = Qt.KeyboardModifier.NoModifier
MOD = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
T0 = datetime(2026, 6, 1, 9, 0, 0)
KEYS = [f"c_{i:04d}" for i in range(8)]


def compare_folder(tmp_path: Path, size: tuple[int, int] = scenes.SIZE) -> Path:
    shots = [*scenes.shots("c", scenes.burst(8, seed=7, size=size), T0, 0.3),
             *scenes.shots("z", [scenes.scene("city", 9, size=size)], T0 + timedelta(minutes=5), 1)]
    return scenes.write_series(tmp_path / "compare", shots)


def _rate(qtbot, window: MainWindow, folder: Path) -> MainWindow:  # noqa: ANN001
    open_grouped(qtbot, window, folder)
    assert window.grouping.group_of(KEYS[0]).members == tuple(KEYS)
    window.store.set_setting("auto_advance", "false")
    for row in range(6):
        window.gallery.list.select_row(row)
        press(qtbot, window, Qt.Key.Key_3)
    window.gallery.list.select_row(0)
    return window


@pytest.fixture
def rated(qtbot, window: MainWindow, tmp_path: Path) -> MainWindow:  # noqa: ANN001
    """One group of 8; the first 6 rated 3 stars."""
    return _rate(qtbot, window, compare_folder(tmp_path))


def open_compare(qtbot, window: MainWindow) -> CompareView:  # noqa: ANN001
    press(qtbot, window, Qt.Key.Key_C)
    assert window.stack.currentIndex() == COMPARE_PAGE
    return window.compare


def mark(window: MainWindow, key: str) -> Mark:
    it = window.model.item(key)
    assert it is not None
    return it.mark


# -- keys (T034) ---------------------------------------------------------------------------------


def test_candidates_by_stars_and_counter(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    rated.store.set_setting("compare.min_rating", "3")
    view = open_compare(qtbot, rated)
    s = view.session
    assert s is not None and s.source is Source.STARS and s.threshold == 3
    assert s.candidates == KEYS[:6]
    assert view.counter_text() == "1–4 of 6"
    assert view.shown_keys() == KEYS[:4]
    assert rated.active_contexts() == ["C"]


def test_sliding_and_focus(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    view = open_compare(qtbot, rated)
    press(qtbot, rated, Qt.Key.Key_PageDown)
    assert view.counter_text() == "5–6 of 6" and view.shown_keys() == KEYS[4:6]
    press(qtbot, rated, Qt.Key.Key_PageUp)
    assert view.session.first == 0
    press(qtbot, rated, Qt.Key.Key_Right)
    assert view.session.focus == 1
    press(qtbot, rated, Qt.Key.Key_Down)
    assert view.session.focus == 3 and view.session.first == 0
    press(qtbot, rated, Qt.Key.Key_Down)  # past the bottom row: slides by one row
    assert view.session.focus == 5 and view.session.first == 2
    press(qtbot, rated, Qt.Key.Key_Home)
    assert view.session.focus == 0 and view.session.first == 0
    press(qtbot, rated, Qt.Key.Key_End)
    assert view.session.focus == 5 and view.session.focus in range(view.session.first, view.session.first + 4)


def test_remove_rejects_and_refills_and_undo_restores(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    view = open_compare(qtbot, rated)
    press(qtbot, rated, Qt.Key.Key_X)
    assert mark(rated, KEYS[0]) is Mark.REJECT
    assert view.session.candidates == KEYS[1:6]
    assert view.shown_keys() == KEYS[1:5]  # the next candidate moved up, order kept
    assert view.counter_text() == "1–4 of 5"
    press(qtbot, rated, Qt.Key.Key_Right)
    press(qtbot, rated, Qt.Key.Key_Delete)
    assert view.session.candidates == [KEYS[1], *KEYS[3:6]]
    press(qtbot, rated, Qt.Key.Key_Z, MOD)
    assert view.session.candidates == KEYS[1:6] and mark(rated, KEYS[2]) is Mark.NONE
    press(qtbot, rated, Qt.Key.Key_Z, MOD)
    assert view.session.candidates == KEYS[:6]  # back at its place


def test_layout_follows_the_remaining_count(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    view = open_compare(qtbot, rated)
    assert view.session.layout() == (2, 2)
    for _ in range(4):
        press(qtbot, rated, Qt.Key.Key_X)
    assert view.session.layout() == (2, 1)
    press(qtbot, rated, Qt.Key.Key_X)
    assert view.session.layout() == (1, 1)
    tiles = view.tile_rects()
    assert len(tiles) == 1 and tiles[0].width() > view.width() * 0.8


def test_keep_rate_clear_act_on_the_focused_photo(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    view = open_compare(qtbot, rated)
    press(qtbot, rated, Qt.Key.Key_Right)
    press(qtbot, rated, Qt.Key.Key_P)
    assert mark(rated, KEYS[1]) is Mark.KEEP and KEYS[1] in view.session.candidates
    press(qtbot, rated, Qt.Key.Key_5)
    assert rated.model.item(KEYS[1]).rating == 5
    press(qtbot, rated, Qt.Key.Key_U)
    press(qtbot, rated, Qt.Key.Key_0)
    assert mark(rated, KEYS[1]) is Mark.NONE and rated.model.item(KEYS[1]).rating == 0
    assert view.session.focus == 1


def test_threshold_keys_rebuild_candidates(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    view = open_compare(qtbot, rated)
    press(qtbot, rated, Qt.Key.Key_0, SHIFT)
    assert view.session.source is Source.ALL and view.session.candidates == KEYS
    press(qtbot, rated, Qt.Key.Key_3, SHIFT)
    assert view.session.candidates == KEYS[:6] and rated.store.get_int("compare.min_rating") == 3
    press(qtbot, rated, Qt.Key.Key_5, SHIFT)  # nobody has 5 stars: unchanged, with a message
    assert view.session.candidates == KEYS[:6]
    assert "5" in rated.statusBar().currentMessage()


def test_enter_keeps_the_remaining_and_returns(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    view = open_compare(qtbot, rated)
    for _ in range(4):
        press(qtbot, rated, Qt.Key.Key_X)
    press(qtbot, rated, Qt.Key.Key_Right)
    focused = view.session.candidates[view.session.focus]
    press(qtbot, rated, Qt.Key.Key_Return)
    assert rated.stack.currentIndex() == GALLERY_PAGE
    assert [mark(rated, k) for k in KEYS[4:6]] == [Mark.KEEP, Mark.KEEP]
    assert [mark(rated, k) for k in KEYS[6:]] == [Mark.NONE, Mark.NONE]  # not candidates
    assert rated.gallery.list.current_key() == focused
    press(qtbot, rated, Qt.Key.Key_Z, MOD)  # one step
    assert [mark(rated, k) for k in KEYS[4:6]] == [Mark.NONE, Mark.NONE]


def test_escape_leaves_without_marking(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    open_compare(qtbot, rated)
    press(qtbot, rated, Qt.Key.Key_Escape)
    assert rated.stack.currentIndex() == GALLERY_PAGE
    assert all(mark(rated, k) is Mark.NONE for k in KEYS)


def test_selection_is_used_as_candidates(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    from PySide6.QtCore import QItemSelectionModel

    lst = rated.gallery.list
    lst.select_row(7)
    for row in (2, 6):
        lst.selectionModel().select(rated.proxy.index(row, 0), QItemSelectionModel.SelectionFlag.Select)
    view = open_compare(qtbot, rated)
    assert view.session.source is Source.SELECTION
    assert view.session.candidates == [KEYS[2], KEYS[6], KEYS[7]]


def test_no_candidates_explains(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    lst = rated.gallery.list
    lst.select_row(0)
    from PySide6.QtCore import QItemSelectionModel

    for row in range(1, 8):
        lst.selectionModel().select(rated.proxy.index(row, 0), QItemSelectionModel.SelectionFlag.Select)
    press(qtbot, rated, Qt.Key.Key_X)  # reject the whole group
    lst.select_row(0)
    press(qtbot, rated, Qt.Key.Key_C)
    assert rated.stack.currentIndex() == GALLERY_PAGE
    assert "No photo" in rated.statusBar().currentMessage()


def test_open_from_the_large_view(qtbot, rated: MainWindow) -> None:  # noqa: ANN001
    rated.gallery.list.select_row(2)
    rated.open_loupe()
    view = open_compare(qtbot, rated)
    assert view.session.candidates == KEYS[:6]
    assert view.session.candidates[view.session.focus] == KEYS[2]


# -- pointer (T035) --------------------------------------------------------------------------------


def _wheel(w: CompareView, pos: QPointF, dy: int, mods: Qt.KeyboardModifier = NO_MOD,
           trackpad: bool = False, dx: int = 0) -> None:
    if trackpad:
        ev = QWheelEvent(pos, w.mapToGlobal(pos), QPoint(dx, dy), QPoint(dx * 3, dy * 3), Qt.MouseButton.NoButton,
                         mods, Qt.ScrollPhase.ScrollUpdate, False)
    else:
        ev = QWheelEvent(pos, w.mapToGlobal(pos), QPoint(), QPoint(0, dy), Qt.MouseButton.NoButton, mods,
                         Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(w, ev)


def _tile_center(w: CompareView, i: int) -> QPointF:
    return QPointF(w.tile_rects()[i].center())


@pytest.fixture
def cmp(qtbot, window: MainWindow, tmp_path: Path) -> CompareView:  # noqa: ANN001
    """As ``rated``, with photos large enough to zoom into (fit < 100 % in a tile)."""
    rated = _rate(qtbot, window, compare_folder(tmp_path, size=(1800, 1200)))
    rated.resize(1200 + rated.sidebar.width(), 800)
    rated.store.set_setting("compare.link_zoom", "false")  # per photo; tests that need it link it
    view = open_compare(qtbot, rated)
    qtbot.waitUntil(lambda: all(view.image_for(k) is not None for k in view.shown_keys()), timeout=10000)
    return view


def test_wheel_slides_at_fit_and_zoomed(cmp: CompareView) -> None:
    _wheel(cmp, _tile_center(cmp, 0), -120)
    assert cmp.session.first == 4
    _wheel(cmp, _tile_center(cmp, 0), 120)
    assert cmp.session.first == 0
    cmp.toggle_zoom(_tile_center(cmp, 0))
    assert cmp.session.view.scale is not None
    _wheel(cmp, _tile_center(cmp, 0), -120)
    assert cmp.session.first == 4


def _scales(w: CompareView) -> list[float | None]:
    return [t.state.scale for t in w.tiles()]


def test_mod_wheel_and_pinch_zoom_the_photo_under_the_pointer(cmp: CompareView) -> None:
    """Feature 009: each photo zooms on its own (contracts/comparison-zoom.md)."""
    _wheel(cmp, _tile_center(cmp, 1), 240, MOD)
    scales = _scales(cmp)
    assert scales[1] is not None and scales[0] is None and scales[2] is None and scales[3] is None
    ev = QNativeGestureEvent(Qt.NativeGestureType.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(), 2,
                             _tile_center(cmp, 2), _tile_center(cmp, 2), cmp.mapToGlobal(_tile_center(cmp, 2)),
                             0.3, QPointF(), 0)
    QApplication.sendEvent(cmp, ev)
    after = _scales(cmp)
    assert after[2] is not None and after[1] == scales[1]  # the other zoomed photo keeps its zoom


def test_swipe_slides_at_fit_and_pans_when_zoomed(cmp: CompareView) -> None:
    for _ in range(3):
        _wheel(cmp, _tile_center(cmp, 0), 0, trackpad=True, dx=-50)
    assert cmp.session.first == 4  # ≥ 120 px swiped: one page
    cmp.session.first = cmp.session.focus = 0
    cmp.toggle_zoom(_tile_center(cmp, 0))
    before = cmp.tiles()[0].state.center
    _wheel(cmp, _tile_center(cmp, 0), -40, trackpad=True, dx=-40)
    assert cmp.tiles()[0].state.center != before and cmp.session.first == 0
    assert cmp.tiles()[1].state.scale is None  # the photo next to it was not touched


def test_click_focuses_and_double_click_toggles_zoom(cmp: CompareView) -> None:
    QTest.mouseClick(cmp, Qt.MouseButton.LeftButton, NO_MOD, _tile_center(cmp, 3).toPoint())
    assert cmp.session.focus == 3
    QTest.mouseDClick(cmp, Qt.MouseButton.LeftButton, NO_MOD, _tile_center(cmp, 2).toPoint())
    assert cmp.session.view.scale is not None
    QTest.mouseDClick(cmp, Qt.MouseButton.LeftButton, NO_MOD, _tile_center(cmp, 2).toPoint())
    assert cmp.session.view.scale is None
