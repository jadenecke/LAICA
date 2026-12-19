"""Feature 017 (US5): more photos per comparison page."""

from __future__ import annotations

from PySide6.QtCore import Qt

from laica.core.models import Mark
from laica.ui.main_window import MainWindow
from tests.ui.conftest import press
from tests.ui.test_compare import open_compare, rated  # noqa: F401 - fixture

ALT = Qt.KeyboardModifier.AltModifier


def test_grid_sizes_keys_and_memory(qtbot, rated: MainWindow) -> None:  # noqa: ANN001, F811
    view = open_compare(qtbot, rated)
    s = view.session
    assert s is not None and s.per_page == 4
    press(qtbot, rated, Qt.Key.Key_Plus, ALT)
    assert s.per_page == 6 and len(view.tile_rects()) == min(6, len(s.candidates))
    assert rated.store.get_int("compare.grid") == 6
    press(qtbot, rated, Qt.Key.Key_Plus, ALT)
    assert s.per_page == 9 and len(view.tile_rects()) == len(s.candidates[:9])
    # Keep / zoom still act on the focused photo.
    s.focus = 2
    key = s.focus_key
    press(qtbot, rated, Qt.Key.Key_P)
    assert key is not None and rated.model.item(key).mark is Mark.KEEP  # type: ignore[union-attr]
    press(qtbot, rated, Qt.Key.Key_Plus)  # zoom acts on the focused photo (shared when linked)
    assert s.view.scale is not None
    press(qtbot, rated, Qt.Key.Key_Z)
    press(qtbot, rated, Qt.Key.Key_Minus, ALT)
    press(qtbot, rated, Qt.Key.Key_Minus, ALT)
    press(qtbot, rated, Qt.Key.Key_Minus, ALT)
    assert s.per_page == 2 and len(view.tile_rects()) == 2
    press(qtbot, rated, Qt.Key.Key_Escape)
    again = open_compare(qtbot, rated)
    assert again.session is not None and again.session.per_page == 2  # remembered


def test_stepper_click(qtbot, rated: MainWindow) -> None:  # noqa: ANN001, F811
    view = open_compare(qtbot, rated)
    minus, _label, plus = view.grid_controls()
    qtbot.mouseClick(view, Qt.MouseButton.LeftButton, pos=plus.center())
    assert view.session is not None and view.session.per_page == 6
    qtbot.mouseClick(view, Qt.MouseButton.LeftButton, pos=minus.center())
    assert view.session.per_page == 4
