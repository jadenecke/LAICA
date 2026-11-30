"""Drag and drop between groups (feature 003, T024, contracts/pointer-input.md, research G8)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QApplication

from laica.ui.gallery_view import GalleryList
from laica.ui.main_window import MainWindow
from tests.ui.test_groups import EXPECTED, grouped, shown_groups  # noqa: F401 - fixture

# PySide marks the (only) Qt 6 constructors of synthetic drag events as deprecated.
pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

MOVE = Qt.DropAction.MoveAction
LEFT = Qt.MouseButton.LeftButton
NOMOD = Qt.KeyboardModifier.NoModifier


def cell_point(window: MainWindow, key: str, fx: float) -> QPoint:
    """A point at fraction ``fx`` across the grid cell of ``key`` (vertical centre)."""
    lst = window.gallery.list
    row = window.proxy.row_of(key)
    assert row is not None
    rect = lst.visualRect(window.proxy.index(row, 0))
    grid = lst.gridSize().width()
    left = rect.center().x() + 1 - grid // 2
    return QPoint(int(left + fx * grid), rect.center().y())


def drop(lst: GalleryList, mime: QMimeData, pos: QPoint) -> None:
    vp = lst.viewport()
    enter = QDragEnterEvent(QPoint(pos), MOVE, mime, LEFT, NOMOD)
    QApplication.sendEvent(vp, enter)
    move = QDragMoveEvent(QPoint(pos), MOVE, mime, LEFT, NOMOD)
    QApplication.sendEvent(vp, move)
    ev = QDropEvent(QPointF(pos), MOVE, mime, LEFT, NOMOD)
    QApplication.sendEvent(vp, ev)
    QApplication.processEvents()


def test_drop_on_a_photo_joins_its_group(grouped: MainWindow) -> None:  # noqa: F811
    lst = grouped.gallery.list
    pos = cell_point(grouped, "b_0001", 0.5)
    mime = lst.mime_for(["s_0000"])
    vp = lst.viewport()
    QApplication.sendEvent(vp, QDragEnterEvent(QPoint(pos), MOVE, mime, LEFT, NOMOD))
    QApplication.sendEvent(vp, QDragMoveEvent(QPoint(pos), MOVE, mime, LEFT, NOMOD))
    target = lst.drop_target
    assert target is not None and not target.new_group
    assert grouped.gallery.delegate.drop_group == grouped.grouping.group_of("b_0001").id  # indicator
    QApplication.sendEvent(vp, QDropEvent(QPointF(pos), MOVE, mime, LEFT, NOMOD))
    QApplication.processEvents()
    assert shown_groups(grouped) == [EXPECTED[0], EXPECTED[1] + EXPECTED[2], EXPECTED[3]]
    assert grouped.gallery.delegate.drop_group is None  # indicator cleared


def test_drop_at_a_boundary_creates_a_new_group(grouped: MainWindow) -> None:  # noqa: F811
    lst = grouped.gallery.list
    drop(lst, lst.mime_for(["a_0003", "a_0004"]), cell_point(grouped, "b_0000", 0.08))
    groups = shown_groups(grouped)
    assert ("a_0003", "a_0004") in groups
    assert EXPECTED[0][:3] in groups and EXPECTED[1] in groups


def test_drop_on_the_own_group_changes_nothing(grouped: MainWindow) -> None:  # noqa: F811
    lst = grouped.gallery.list
    drop(lst, lst.mime_for(["a_0001"]), cell_point(grouped, "a_0003", 0.5))
    assert shown_groups(grouped) == EXPECTED
    assert not grouped.history.can_undo


def test_drop_is_one_undoable_step(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001, F811
    lst = grouped.gallery.list
    drop(lst, lst.mime_for(["d_0000"]), cell_point(grouped, "s_0000", 0.5))
    assert ("s_0000", "d_0000") in shown_groups(grouped) or ("d_0000", "s_0000") in shown_groups(grouped)
    grouped.undo()
    assert shown_groups(grouped) == EXPECTED


def test_external_folder_drop_still_opens_it(grouped: MainWindow, tmp_path: Path) -> None:  # noqa: F811
    other = tmp_path / "other"
    other.mkdir()
    opened: list[Path] = []
    grouped.open_folder = lambda p: opened.append(p)  # type: ignore[method-assign]
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(other))])
    drop(grouped.gallery.list, mime, cell_point(grouped, "a_0001", 0.5))
    assert opened == [other]
