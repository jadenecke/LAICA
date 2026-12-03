"""Stacks in the comparison grid (feature 004 US2, T031; FR-012a)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.models import Mark
from laica.ui.main_window import COMPARE_PAGE, GALLERY_PAGE, MainWindow
from tests.helpers.makernotes import SHORT, fuji, fuji_series
from tests.ui.conftest import press
from tests.ui.test_groups import open_grouped

MOD = Qt.KeyboardModifier.ControlModifier
T0 = datetime(2026, 11, 30, 22, 59, 9)
BRACKET = ("dscf0010", "dscf0011", "dscf0012")


def folder(tmp_path: Path) -> Path:
    shots = [
        ("DSCF0001", T0, fuji(), None),
        ("DSCF0002", T0 + timedelta(seconds=1), fuji(), None),
        *[(f"DSCF{10 + i:04d}", T0 + timedelta(seconds=2 + 0.2 * i), fuji(auto_bracketing=1, sequence=i + 1, drive=0),
           {0x8827: (SHORT, (iso,))}) for i, iso in enumerate((2500, 5000, 1250))],
    ]
    return fuji_series(tmp_path / "cmp", shots)


def start(qtbot, window: MainWindow, tmp_path: Path, key: str) -> None:  # noqa: ANN001
    open_grouped(qtbot, window, folder(tmp_path))
    qtbot.waitUntil(lambda: len(window.stacks) == 1, timeout=5000)
    assert len(window.grouping.groups) == 1  # type: ignore[union-attr]
    window.gallery.list.select_row(window.proxy.row_of(key))  # type: ignore[arg-type]
    QApplication.processEvents()


def marks(window: MainWindow) -> list[Mark]:
    return [window.model.item(k).mark for k in BRACKET]  # type: ignore[union-attr]


def test_a_closed_stack_is_one_candidate(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    start(qtbot, window, tmp_path, "dscf0001")
    press(qtbot, window, Qt.Key.Key_C)
    assert window.stack.currentIndex() == COMPARE_PAGE
    s = window.compare.session
    assert s is not None and s.candidates == ["dscf0001", "dscf0002", "dscf0010"]
    s.focus = 2
    press(qtbot, window, Qt.Key.Key_X)  # rejects the whole stack, which leaves the grid
    assert marks(window) == [Mark.REJECT] * 3 and s.candidates == ["dscf0001", "dscf0002"]
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    assert marks(window) == [Mark.NONE] * 3 and "dscf0010" in s.candidates
    press(qtbot, window, Qt.Key.Key_Return)  # finish: the remaining candidates are kept
    assert window.stack.currentIndex() == GALLERY_PAGE
    assert marks(window) == [Mark.KEEP] * 3


def test_inside_an_open_stack_its_frames_are_compared(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    start(qtbot, window, tmp_path, "dscf0010")
    press(qtbot, window, Qt.Key.Key_E)
    press(qtbot, window, Qt.Key.Key_C)
    s = window.compare.session
    assert s is not None and s.candidates == list(BRACKET)
    s.focus = 1
    press(qtbot, window, Qt.Key.Key_X)
    assert marks(window) == [Mark.NONE, Mark.REJECT, Mark.NONE]
