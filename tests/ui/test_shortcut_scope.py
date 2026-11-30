"""Key dispatch is scoped to the main window and skips text fields (research H1, T002)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget

from laica.core.models import Mark
from laica.ui.main_window import MainWindow
from tests.ui.conftest import open_and_wait, press, send_key


def _current_mark(window: MainWindow) -> Mark:
    it = window.current_item()
    assert it is not None
    return it.mark


def test_typing_in_another_window_does_not_dispatch(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    other = QWidget()
    qtbot.addWidget(other)
    lay = QVBoxLayout(other)
    edit = QLineEdit()
    lay.addWidget(edit)
    other.show()
    qtbot.waitExposed(other)
    other.activateWindow()
    edit.setFocus()
    send_key(qtbot, edit, Qt.Key.Key_P, text="p")
    QApplication.processEvents()
    assert edit.text() == "p"
    assert _current_mark(window) is Mark.NONE


def test_text_field_inside_main_window_does_not_dispatch(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    edit = QLineEdit(window)
    edit.show()
    edit.setFocus()
    send_key(qtbot, window, Qt.Key.Key_X, text="x")
    QApplication.processEvents()
    assert edit.text() == "x"
    assert _current_mark(window) is Mark.NONE


def test_main_window_still_dispatches(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.store.set_setting("auto_advance", "false")
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_P)
    assert _current_mark(window) is Mark.KEEP
