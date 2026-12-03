"""Type filters and stack navigation (feature 004 US4, T053; FR-019, FR-020)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.ui.main_window import LOUPE_PAGE, MainWindow
from tests.helpers.makernotes import SHORT, fuji, fuji_series
from tests.ui.conftest import open_and_wait, press

MOD = Qt.KeyboardModifier.ControlModifier
ALT_SHIFT = Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier
T0 = datetime(2026, 11, 30, 22, 59, 9)


def folder(tmp_path: Path) -> Path:
    """plain p1, HDR h, ISO bracket b1–b3, plain p2, in-camera panorama c, multiple exposure m1–m3 + r."""
    shots = [
        ("DSCF0001", T0, fuji(), None),
        ("DSCF0002", T0 + timedelta(seconds=10), fuji(picture_mode=0x30, composite=128, composite_count=3), None),
        *[(f"DSCF{10 + i:04d}", T0 + timedelta(seconds=20 + 0.2 * i), fuji(auto_bracketing=1, sequence=i + 1, drive=0),
           {0x8827: (SHORT, (iso,))}) for i, iso in enumerate((2500, 5000, 1250))],
        ("DSCF0020", T0 + timedelta(seconds=40), fuji(), None),
        ("DSCF0021", T0 + timedelta(seconds=50), fuji(picture_mode=0x16, composite=32, composite_count=20), None),
        *[(f"DSCF{30 + i:04d}", T0 + timedelta(seconds=60 + 5 * i), fuji(), None) for i in range(3)],
        ("DSCF0033", T0 + timedelta(seconds=76), fuji(composite=1024, composite_count=3, multiple_exposure=1), None),
    ]
    return fuji_series(tmp_path / "f", shots)


def opened(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, folder(tmp_path))
    qtbot.waitUntil(lambda: len(window.stacks) == 2, timeout=5000)


def test_type_filters_by_key_and_chip(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    opened(qtbot, window, tmp_path)
    press(qtbot, window, Qt.Key.Key_5, MOD)
    assert window.proxy.visible_keys() == ["dscf0002", "dscf0033"]  # HDR and the multi-exposure stack
    press(qtbot, window, Qt.Key.Key_6, MOD)
    assert window.proxy.visible_keys() == ["dscf0010"]  # the bracket, by its cover
    window.registry.trigger("stack.toggle")
    assert window.proxy.visible_keys() == ["dscf0010", "dscf0011", "dscf0012"]
    press(qtbot, window, Qt.Key.Key_7, MOD)
    assert window.proxy.visible_keys() == ["dscf0021"]
    press(qtbot, window, Qt.Key.Key_8, MOD)
    assert window.proxy.visible_keys() == ["dscf0001", "dscf0020"]
    press(qtbot, window, Qt.Key.Key_8, MOD)  # the same key again: off
    assert window.proxy.type_filter is None
    window.sidebar.filter_chips["Panoramas"].click()
    QApplication.processEvents()
    assert window.proxy.visible_keys() == ["dscf0021"] and window.sidebar.filter_chips["Panoramas"].isChecked()
    press(qtbot, window, Qt.Key.Key_Escape)
    # Filters cleared; the bracket opened above is still open (3 frames instead of its tile).
    assert window.proxy.type_filter is None and len(window.proxy.visible_keys()) == 8


def test_next_and_previous_stack(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    opened(qtbot, window, tmp_path)
    window.gallery.list.select_row(0)
    press(qtbot, window, Qt.Key.Key_Down, ALT_SHIFT)
    assert window.gallery.list.current_key() == "dscf0010"
    press(qtbot, window, Qt.Key.Key_Down, ALT_SHIFT)
    assert window.gallery.list.current_key() == "dscf0033"
    press(qtbot, window, Qt.Key.Key_Down, ALT_SHIFT)  # no further stack: stays
    assert window.gallery.list.current_key() == "dscf0033"
    press(qtbot, window, Qt.Key.Key_Up, ALT_SHIFT)
    assert window.gallery.list.current_key() == "dscf0010"
    # In the large view too.
    window.gallery.list.select_row(0)
    window.open_loupe()
    assert window.stack.currentIndex() == LOUPE_PAGE
    press(qtbot, window, Qt.Key.Key_Down, ALT_SHIFT)
    assert window.loupe.key == "dscf0010"
