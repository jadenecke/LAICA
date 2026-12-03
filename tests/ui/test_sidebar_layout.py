"""Sidebar sections resized by dragging the separator below them; heights kept between sessions."""

from __future__ import annotations

import json

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication

from laica.ui.main_window import MainWindow
from laica.ui.shortcuts import ActionRegistry
from laica.ui.sidebar import PEOPLE_HEIGHT, _Grip


def grip_below(window: MainWindow, title: str) -> _Grip:
    area = window.sidebar.sections[title]
    return next(g for g in window.sidebar.findChildren(_Grip) if g.area is area)


def test_drag_a_separator_and_keep_it(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    window.resize(1200, 900)
    window.set_sidebar_visible(True)
    QApplication.processEvents()
    people = window.sidebar.sections["People"]
    photo = window.sidebar.sections["Photo"]
    assert people.height() == PEOPLE_HEIGHT
    photo_natural = photo.height()
    grip = grip_below(window, "People")
    mid = QPoint(grip.width() // 2, grip.height() // 2)
    qtbot.mousePress(grip, Qt.MouseButton.LeftButton, pos=mid)
    qtbot.mouseMove(grip, mid + QPoint(0, 80))
    qtbot.mouseRelease(grip, Qt.MouseButton.LeftButton, pos=mid + QPoint(0, 80))
    QApplication.processEvents()
    assert people.height() == PEOPLE_HEIGHT + 80
    assert photo.height() == photo_natural  # only the section above the separator changes
    assert json.loads(window.store.get_setting("view.sidebar_layout") or "") == {"People": PEOPLE_HEIGHT + 80}

    other = MainWindow(window.store, ActionRegistry())  # the next session reads the same preferences
    qtbot.addWidget(other)
    other.resize(1200, 900)
    other.show()
    other.set_sidebar_visible(True)
    QApplication.processEvents()
    assert other.sidebar.sections["People"].height() == PEOPLE_HEIGHT + 80
    grip_below(other, "People").mouseDoubleClickEvent(None)  # double-click: natural height again
    QApplication.processEvents()
    assert other.sidebar.sections["People"].height() == PEOPLE_HEIGHT
    assert window.store.get_setting("view.sidebar_layout") == ""
    other.shutdown()


def test_a_section_shrinks_to_its_heading_and_scrolls(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    window.set_sidebar_visible(True)
    photo = window.sidebar.sections["Photo"]
    photo.set_height(0)
    QApplication.processEvents()
    assert photo.height() == photo.minimum > 0
    assert photo.verticalScrollBar().maximum() > 0  # its rows are still reachable


def test_a_small_section_shows_its_scroll_bar(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    window.resize(1200, 700)
    window.show()
    window.set_sidebar_visible(True)
    progress = window.sidebar.sections["Progress"]
    progress.set_height(50)
    bar = progress.verticalScrollBar()
    QApplication.processEvents()
    qtbot.waitUntil(lambda: bar.isVisible() and bar.maximum() > 0, timeout=2000)
    # the bar is inside the visible part of the sidebar (not hidden under its own scroll bar)
    right = progress.mapTo(window.sidebar.viewport(), progress.rect().topRight()).x()
    assert right < window.sidebar.viewport().width()
