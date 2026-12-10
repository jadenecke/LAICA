"""Per-photo zoom and Link zoom in the comparison (feature 009, T030, contracts/comparison-zoom.md)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from laica.ui.compare_view import CompareView
from laica.ui.main_window import MainWindow
from tests.ui.conftest import press
from tests.ui.test_compare import NO_MOD, _tile_center, _wheel, cmp  # noqa: F401 - fixture

MOD = Qt.KeyboardModifier.ControlModifier


def _scales(w: CompareView) -> list[float | None]:
    return [t.state.scale for t in w.tiles()]


def _window(w: CompareView) -> MainWindow:
    win = w.window()
    assert isinstance(win, MainWindow)
    return win


def test_drag_pans_only_the_pressed_photo(cmp: CompareView) -> None:  # noqa: F811
    QTest.mouseDClick(cmp, Qt.MouseButton.LeftButton, NO_MOD, _tile_center(cmp, 1).toPoint())
    assert _scales(cmp)[1] is not None
    before = [t.state.center for t in cmp.tiles()]
    start = _tile_center(cmp, 1).toPoint()
    QTest.mousePress(cmp, Qt.MouseButton.LeftButton, NO_MOD, start)
    QTest.mouseMove(cmp, start + QPointF(40, 30).toPoint())
    QTest.mouseRelease(cmp, Qt.MouseButton.LeftButton, NO_MOD, start + QPointF(40, 30).toPoint())
    after = [t.state.center for t in cmp.tiles()]
    assert after[1] != before[1]
    assert after[0] == before[0] and after[2] == before[2] and after[3] == before[3]


def test_keys_zoom_the_focused_photo(qtbot, cmp: CompareView) -> None:  # noqa: ANN001, F811
    win = _window(cmp)
    QTest.mouseClick(cmp, Qt.MouseButton.LeftButton, NO_MOD, _tile_center(cmp, 2).toPoint())
    assert cmp.session.focus == 2
    press(qtbot, win, Qt.Key.Key_Plus)
    scales = _scales(cmp)
    assert scales[2] is not None and scales.count(None) == 3
    press(qtbot, win, Qt.Key.Key_Z)  # Z toggles the focused photo back to fit
    assert _scales(cmp)[2] is None


def test_link_zoom_moves_all_photos_together_and_is_remembered(qtbot, cmp: CompareView) -> None:  # noqa: ANN001, F811
    win = _window(cmp)
    _wheel(cmp, _tile_center(cmp, 0), 240, MOD)
    zoomed = _scales(cmp)[0]
    assert zoomed is not None and _scales(cmp)[1] is None
    press(qtbot, win, Qt.Key.Key_L)
    assert cmp.session.linked and win.store.get_bool("compare.link_zoom")
    assert {round(s or 0, 4) for s in _scales(cmp)} == {round(zoomed, 4)}  # all take the focused photo's zoom
    _wheel(cmp, _tile_center(cmp, 3), 240, MOD)
    linked = _scales(cmp)
    assert len({round(s or 0, 4) for s in linked}) == 1 and (linked[0] or 0) > zoomed
    press(qtbot, win, Qt.Key.Key_L)  # off: each keeps what it shows, then moves alone
    assert not cmp.session.linked and not win.store.get_bool("compare.link_zoom")
    _wheel(cmp, _tile_center(cmp, 3), -240, MOD)
    assert _scales(cmp)[0] == linked[0] and _scales(cmp)[3] != linked[3]


def test_link_setting_applies_to_the_next_comparison(qtbot, cmp: CompareView) -> None:  # noqa: ANN001, F811
    win = _window(cmp)
    press(qtbot, win, Qt.Key.Key_L)
    press(qtbot, win, Qt.Key.Key_Escape)
    from tests.ui.test_compare import open_compare

    view = open_compare(qtbot, win)
    assert view.session is not None and view.session.linked


def test_a_photo_that_slides_in_starts_at_fit(cmp: CompareView) -> None:  # noqa: F811
    QTest.mouseDClick(cmp, Qt.MouseButton.LeftButton, NO_MOD, _tile_center(cmp, 0).toPoint())
    assert _scales(cmp)[0] is not None
    cmp.slide(1)
    assert all(s is None for s in _scales(cmp))
    cmp.slide(-1)
    assert _scales(cmp)[0] is not None  # its own zoom is kept while it stays a candidate


def test_zoom_is_linked_by_default(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    """After the walkthrough: by default zooming moves all four photos together."""
    from tests.ui.test_compare import _rate, compare_folder, open_compare

    rated = _rate(qtbot, window, compare_folder(tmp_path, size=(1800, 1200)))
    rated.resize(1200 + rated.sidebar.width(), 800)
    view = open_compare(qtbot, rated)
    assert view.session is not None and view.session.linked
    qtbot.waitUntil(lambda: all(view.image_for(k) is not None for k in view.shown_keys()), timeout=10000)
    _wheel(view, _tile_center(view, 0), 240, MOD)
    scales = _scales(view)
    assert scales[0] is not None and len({round(s or 0, 4) for s in scales}) == 1
