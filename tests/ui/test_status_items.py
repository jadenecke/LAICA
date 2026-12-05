"""View and filter items in the status bar (feature 008, T012; contracts/status-bar.md)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.ui.main_window import MainWindow
from tests.ui.conftest import open_and_wait, press

MOD = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def test_view_item_follows_the_view(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.gallery.list.setFocus()
    size = window.gallery.delegate.thumb_size
    text = window.status.view_item.text()
    assert text.startswith(("▦  Gallery", "▤  Groups")) and f"{size} px" in text
    press(qtbot, window, Qt.Key.Key_Plus)
    QApplication.processEvents()
    assert f"{window.gallery.delegate.thumb_size} px" in window.status.view_item.text()
    assert window.gallery.delegate.thumb_size != size
    window.gallery.list.select_row(0)
    window.open_loupe()
    assert window.status.view_item.text() == "◻  Large view · Fit"
    assert window.status.size_row.isHidden()  # the thumbnail size only in the gallery


def test_view_box_has_the_size_slider(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_V, MOD | SHIFT)
    assert window.status.view_box.isVisible()
    slider = window.gallery.size_slider
    assert window.status.size_row.isAncestorOf(slider)
    slider.setValue(slider.minimum())
    assert window.gallery.delegate.thumb_size == slider.minimum()
    window.status.view_box.close()


def test_filter_item_and_box(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.gallery.list.setFocus()
    assert window.status.filter_item.text() == "⏷  All"
    press(qtbot, window, Qt.Key.Key_2, MOD)  # rejected only
    press(qtbot, window, Qt.Key.Key_3, SHIFT)  # ≥ 3 stars
    text = window.status.filter_item.text()
    assert "Rejected" in text and "≥ 3★" in text
    press(qtbot, window, Qt.Key.Key_K, MOD | SHIFT)
    assert window.status.filter_box.isVisible()
    assert window.status.filter_chips["Rejected"].isChecked() and window.status.filter_chips["★3"].isChecked()
    window.status.filter_chips["Rejected"].click()  # an active chip switches off
    assert "Rejected" not in window.status.filter_item.text()
    window.status.filter_chips["Clear"].click()
    assert window.status.filter_item.text() == "⏷  All"
    window.status.filter_box.close()


def test_one_box_at_a_time(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.status.show_view()
    assert window.status.view_box.isVisible()
    window.status.show_filters()
    assert window.status.filter_box.isVisible() and not window.status.view_box.isVisible()
    window.status.show_folder()
    assert not window.status.filter_box.isVisible()
    window.status.popup.close()  # type: ignore[union-attr]


def test_sidebar_is_photo_only(window: MainWindow) -> None:
    assert set(window.sidebar.sections) == {"Group", "People", "Type", "Histogram", "Photo"}
