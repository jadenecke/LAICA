"""Grouped gallery (feature 003): US1 display and navigation (T012), US2 edits (T023),
US5 names (T051)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.models import Mark, SortOrder
from laica.ui.gallery_model import GroupInfo, GroupRole
from laica.ui.main_window import MainWindow
from tests.helpers import scenes
from tests.ui.conftest import open_and_wait, press

ALT = Qt.KeyboardModifier.AltModifier
SHIFT_ = Qt.KeyboardModifier.ShiftModifier
DAY1 = datetime(2026, 6, 1, 9, 0, 0)
DAY2 = datetime(2026, 6, 2, 15, 0, 0)

# Expected groups of ``groups_folder`` (refined): a burst, a different subject half a second
# later (time alone would join them), a lone shot, and a burst on the next day.
EXPECTED = [
    ("a_0000", "a_0001", "a_0002", "a_0003", "a_0004"),
    ("b_0000", "b_0001", "b_0002", "b_0003"),
    ("s_0000",),
    ("d_0000", "d_0001", "d_0002"),
]


def groups_folder(tmp_path: Path) -> Path:
    shots = [
        *scenes.shots("a", scenes.burst(5, seed=1, kind="bird"), DAY1, 0.3),
        *scenes.shots("b", scenes.burst(4, seed=2, kind="person"), DAY1 + timedelta(seconds=1.7), 0.3,
                      raw=True),
        *scenes.shots("s", [scenes.scene("forest", 3)], DAY1 + timedelta(minutes=10), 1),
        *scenes.shots("d", scenes.burst(3, seed=4, kind="water"), DAY2, 0.5),
    ]
    return scenes.write_series(tmp_path / "groups", shots)


def open_grouped(qtbot, window: MainWindow, folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.grouping_settled, timeout=20000)


def shown_groups(window: MainWindow) -> list[tuple[str, ...]]:
    """Groups as the gallery shows them, from GroupRole in display order."""
    result: list[list[str]] = []
    last = None
    for row in range(window.proxy.rowCount()):
        idx = window.proxy.index(row, 0)
        info = idx.data(GroupRole)
        assert isinstance(info, GroupInfo)
        if info.group_id != last:
            result.append([])
            last = info.group_id
        result[-1].append(window.proxy.key_at(row) or "")
    return [tuple(g) for g in result]


def current(window: MainWindow) -> str | None:
    return window.gallery.list.current_key()


@pytest.fixture
def grouped(qtbot, window: MainWindow, tmp_path: Path) -> MainWindow:  # noqa: ANN001
    open_grouped(qtbot, window, groups_folder(tmp_path))
    return window


# -- US1 -------------------------------------------------------------------------------------------


def test_groups_are_suggested_and_shown(grouped: MainWindow) -> None:
    assert shown_groups(grouped) == EXPECTED
    infos = [grouped.proxy.index(r, 0).data(GroupRole) for r in range(grouped.proxy.rowCount())]
    assert infos[0].name == "2026-06-01 09-00 Series 1"
    assert infos[0].day_start and infos[10].day_start  # first photo of each day carries the date
    assert not infos[1].day_start
    # Faint bands alternate between multi-photo groups; singles have none.
    assert infos[0].tint != infos[5].tint and infos[0].tint is not None
    assert infos[9].tint is None
    assert grouped.store.load_groups(grouped.session.folder_path)  # persisted


def test_descriptors_only_after_metadata_settled(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    seen: list[bool] = []
    original = window.queue_descriptors

    def spy() -> None:
        seen.append(window.metadata_settled)
        original()

    window.queue_descriptors = spy  # type: ignore[method-assign]
    open_grouped(qtbot, window, groups_folder(tmp_path))
    assert seen and all(seen)


def test_selection_is_kept_while_groups_appear(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = groups_folder(tmp_path)
    window.open_folder(folder)
    qtbot.waitUntil(lambda: window.session is not None and window.proxy.rowCount() == 13, timeout=10000)
    window.gallery.list.select_row(7)
    key = current(window)
    qtbot.waitUntil(lambda: window.grouping_settled, timeout=20000)
    assert current(window) == key


def test_reopen_shows_stored_grouping_at_once(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = groups_folder(tmp_path)
    open_grouped(qtbot, window, folder)
    empty = tmp_path / "empty"
    empty.mkdir()
    open_grouped(qtbot, window, empty)  # another folder (empty of photos)
    calls: list[int] = []
    original = window.queue_descriptors
    window.queue_descriptors = lambda: (calls.append(len(window.descriptors_missing())), original())  # type: ignore[method-assign]
    window.open_folder(folder)
    qtbot.waitUntil(lambda: window.session is not None and window.proxy.rowCount() == 13, timeout=10000)
    qtbot.waitUntil(lambda: window.metadata_settled, timeout=10000)
    assert shown_groups(window) == EXPECTED
    qtbot.waitUntil(lambda: window.grouping_settled, timeout=20000)
    assert calls == [0]  # nothing analysed again (FR-006)


def test_group_navigation(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    grouped.gallery.list.select_row(2)
    press(qtbot, grouped, Qt.Key.Key_Down, ALT)
    assert current(grouped) == "b_0000"
    press(qtbot, grouped, Qt.Key.Key_Down, ALT)
    assert current(grouped) == "s_0000"
    grouped.gallery.list.select_row(7)  # b_0002
    press(qtbot, grouped, Qt.Key.Key_Up, ALT)
    assert current(grouped) == "b_0000"  # start of the current group first
    press(qtbot, grouped, Qt.Key.Key_Up, ALT)
    assert current(grouped) == "a_0000"
    # In the large view too.
    grouped.open_loupe()
    press(qtbot, grouped, Qt.Key.Key_Down, ALT)
    assert grouped.loupe.key == "b_0000"


def test_show_groups_toggle_is_remembered(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    press(qtbot, grouped, Qt.Key.Key_G, SHIFT_)
    assert not grouped.store.get_bool("view.groups")
    assert grouped.proxy.index(0, 0).data(GroupRole) is None
    press(qtbot, grouped, Qt.Key.Key_G, SHIFT_)
    assert grouped.store.get_bool("view.groups")
    assert shown_groups(grouped) == EXPECTED


def test_sorting_by_name_hides_groups(grouped: MainWindow) -> None:
    grouped.set_sort_order(SortOrder.FILE_NAME)
    assert grouped.proxy.index(0, 0).data(GroupRole) is None
    assert "capture time" in grouped.sidebar.group_note.text()
    grouped.set_sort_order(SortOrder.CAPTURE_TIME)
    assert shown_groups(grouped) == EXPECTED


def test_sidebar_shows_the_group(grouped: MainWindow) -> None:
    grouped.gallery.list.select_row(6)  # b_0001
    grouped.update_photo_info()
    assert grouped.sidebar.group_name.full_text() == "2026-06-01 09-00 Series 2"
    assert grouped.sidebar.group_position.text() == "Photo 2 of 4"


# -- US2: correcting groups (T023) ---------------------------------------------------------------

SHIFT = Qt.KeyboardModifier.ShiftModifier
MOD = Qt.KeyboardModifier.ControlModifier


def select_key(window: MainWindow, key: str) -> None:
    row = window.proxy.row_of(key)
    assert row is not None
    window.gallery.list.select_row(row)


def undo(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    press(qtbot, window, Qt.Key.Key_Z, MOD)


def redo(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    press(qtbot, window, Qt.Key.Key_Z, MOD | SHIFT)


def test_merge_with_next_and_previous(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    select_key(grouped, "a_0002")
    press(qtbot, grouped, Qt.Key.Key_M)
    assert shown_groups(grouped) == [EXPECTED[0] + EXPECTED[1], *EXPECTED[2:]]
    assert current(grouped) == "a_0002"  # the selection stays
    undo(qtbot, grouped)
    assert shown_groups(grouped) == EXPECTED
    select_key(grouped, "s_0000")
    press(qtbot, grouped, Qt.Key.Key_M, SHIFT)
    assert shown_groups(grouped) == [EXPECTED[0], EXPECTED[1] + EXPECTED[2], EXPECTED[3]]
    redo(qtbot, grouped)  # nothing to redo after a new edit: unchanged
    assert shown_groups(grouped) == [EXPECTED[0], EXPECTED[1] + EXPECTED[2], EXPECTED[3]]


def test_split_and_message_on_first_photo(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    select_key(grouped, "a_0000")
    press(qtbot, grouped, Qt.Key.Key_S)
    assert shown_groups(grouped) == EXPECTED
    assert "first photo" in grouped.statusBar().currentMessage()
    select_key(grouped, "a_0003")
    press(qtbot, grouped, Qt.Key.Key_S)
    assert shown_groups(grouped)[:2] == [EXPECTED[0][:3], EXPECTED[0][3:]]
    undo(qtbot, grouped)
    assert shown_groups(grouped) == EXPECTED
    redo(qtbot, grouped)
    assert shown_groups(grouped)[:2] == [EXPECTED[0][:3], EXPECTED[0][3:]]


def test_move_selection_to_next_and_previous_group(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    select_key(grouped, "a_0004")
    press(qtbot, grouped, Qt.Key.Key_Right, ALT)
    groups = shown_groups(grouped)
    assert groups[0] == EXPECTED[0][:4] and "a_0004" in groups[1]
    select_key(grouped, "s_0000")
    press(qtbot, grouped, Qt.Key.Key_Left, ALT)  # the single joins the previous group and vanishes
    assert len(shown_groups(grouped)) == 3
    undo(qtbot, grouped)
    undo(qtbot, grouped)
    assert shown_groups(grouped) == EXPECTED


def test_edits_survive_reopening(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = groups_folder(tmp_path)
    open_grouped(qtbot, window, folder)
    select_key(window, "b_0001")
    press(qtbot, window, Qt.Key.Key_S)
    select_key(window, "s_0000")
    press(qtbot, window, Qt.Key.Key_M, SHIFT)
    edited = shown_groups(window)
    open_grouped(qtbot, window, tmp_path)
    open_grouped(qtbot, window, folder)
    assert shown_groups(window) == edited


def test_regroup_asks_and_is_undoable(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    select_key(grouped, "a_0002")
    press(qtbot, grouped, Qt.Key.Key_M)
    edited = shown_groups(grouped)
    answers = [False, True]
    asked: list[bool] = []

    def ask() -> bool:
        asked.append(True)
        return answers.pop(0)

    grouped.ask_regroup = ask  # type: ignore[method-assign]
    press(qtbot, grouped, Qt.Key.Key_G, MOD | SHIFT)
    assert shown_groups(grouped) == edited  # declined
    press(qtbot, grouped, Qt.Key.Key_G, MOD | SHIFT)
    assert shown_groups(grouped) == EXPECTED
    assert len(asked) == 2
    undo(qtbot, grouped)
    assert shown_groups(grouped) == edited


def test_read_only_catalog_blocks_edits(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    grouped.store.read_only = True
    select_key(grouped, "a_0002")
    press(qtbot, grouped, Qt.Key.Key_M)
    assert shown_groups(grouped) == EXPECTED
    assert "read-only" in grouped.statusBar().currentMessage()
    grouped.store.read_only = False


# -- US5: names (T051) -----------------------------------------------------------------------------


def _type(qtbot, window: MainWindow, text: str) -> None:  # noqa: ANN001
    edit = window.gallery.list.name_editor
    for ch in text:
        qtbot.keyClick(edit, ch)


def test_f2_renames_in_the_gallery(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    select_key(grouped, "a_0001")
    press(qtbot, grouped, Qt.Key.Key_I)  # the sidebar is not needed for renaming
    press(qtbot, grouped, Qt.Key.Key_F2)
    edit = grouped.gallery.list.name_editor
    assert grouped.sidebar.isHidden() and edit.isVisible() and edit.hasFocus()
    title = grouped.gallery.delegate.title_rects[grouped.grouping.group_of("a_0001").id]
    assert edit.geometry().intersects(title)  # right over the group's name
    edit.selectAll()
    _type(qtbot, grouped, "Heron x")  # "x" is typed, not "reject"
    qtbot.keyClick(edit, Qt.Key.Key_Return)
    assert grouped.grouping.group_of("a_0001").name == "Heron x"
    assert grouped.model.item("a_0001").mark is Mark.NONE
    assert grouped.gallery.list.hasFocus()
    assert grouped.proxy.index(0, 0).data(GroupRole).name == "Heron x"
    press(qtbot, grouped, Qt.Key.Key_Z, MOD)
    assert grouped.grouping.group_of("a_0001").name is None


def test_escape_cancels_and_empty_restores_the_suggestion(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    select_key(grouped, "b_0000")
    press(qtbot, grouped, Qt.Key.Key_F2)
    edit = grouped.gallery.list.name_editor
    edit.selectAll()
    _type(qtbot, grouped, "Nope")
    qtbot.keyClick(edit, Qt.Key.Key_Escape)
    assert grouped.grouping.group_of("b_0000").name is None
    assert edit.text() == "2026-06-01 09-00 Series 2"
    assert grouped.gallery.list.hasFocus()
    press(qtbot, grouped, Qt.Key.Key_F2)
    edit.selectAll()
    _type(qtbot, grouped, "Person")
    qtbot.keyClick(edit, Qt.Key.Key_Return)
    press(qtbot, grouped, Qt.Key.Key_F2)
    edit.clear()
    qtbot.keyClick(edit, Qt.Key.Key_Return)
    assert grouped.grouping.group_of("b_0000").name is None


def test_names_persist_and_follow_merges(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = groups_folder(tmp_path)
    open_grouped(qtbot, window, folder)
    select_key(window, "b_0002")
    press(qtbot, window, Qt.Key.Key_F2)
    window.gallery.list.name_editor.selectAll()
    _type(qtbot, window, "Person")
    qtbot.keyClick(window.gallery.list.name_editor, Qt.Key.Key_Return)
    select_key(window, "a_0000")
    press(qtbot, window, Qt.Key.Key_M)  # unnamed + named: the named one's name wins
    assert window.grouping.group_of("a_0000").name == "Person"
    open_grouped(qtbot, window, tmp_path)
    open_grouped(qtbot, window, folder)
    assert window.grouping.group_of("b_0000").name == "Person"


def test_suggestion_follows_membership(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    select_key(grouped, "s_0000")
    press(qtbot, grouped, Qt.Key.Key_M, SHIFT)
    g = grouped.grouping.group_of("s_0000")
    assert grouped.grouping.display_name(g) == "2026-06-01 09-00 Series 2"
    select_key(grouped, "s_0000")
    press(qtbot, grouped, Qt.Key.Key_S)
    assert grouped.grouping.display_name(grouped.grouping.group_of("s_0000")) == "2026-06-01 09-10-00"


def test_double_click_on_the_pill_renames_elsewhere_opens(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    from PySide6.QtTest import QTest

    from laica.ui.main_window import LOUPE_PAGE

    lst = grouped.gallery.list
    lst.viewport().repaint()  # the pill's place is known once painted
    pill = grouped.gallery.delegate.pill_rects["b_0000"]
    QTest.mouseDClick(lst.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                      pill.center().toPoint())
    assert grouped.gallery.list.name_editor.hasFocus()
    assert grouped.gallery.list.current_key() == "b_0000"
    qtbot.keyClick(grouped.gallery.list.name_editor, Qt.Key.Key_Escape)
    rect = lst.visualRect(grouped.proxy.index(grouped.proxy.row_of("b_0002"), 0))
    QTest.mouseDClick(lst.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center())
    assert grouped.stack.currentIndex() == LOUPE_PAGE and grouped.loupe.key == "b_0002"


def test_band_titles_and_current_group_highlight(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    """Names sit at the top of the bands; the selected photo's group is highlighted."""
    d = grouped.gallery.delegate
    assert d.title_height() > 0
    select_key(grouped, "b_0002")
    assert d.current_group == grouped.grouping.group_of("b_0002").id
    select_key(grouped, "a_0000")
    assert d.current_group == grouped.grouping.group_of("a_0000").id
    info = grouped.proxy.index(0, 0).data(GroupRole)
    assert d.title_text(info, None) == "Mon 01 Jun  ·  09-00 Series 1"
    b = grouped.proxy.index(grouped.proxy.row_of("b_0000"), 0).data(GroupRole)
    assert d.title_text(b, info) == "09-00 Series 2"
    press(qtbot, grouped, Qt.Key.Key_G, SHIFT_)  # bands off: no title strip
    assert d.title_height() == 0
    press(qtbot, grouped, Qt.Key.Key_G, SHIFT_)
    grouped.set_sort_order(SortOrder.FILE_NAME)
    assert d.title_height() == 0


def test_gap_at_group_boundaries_and_landscape_cells(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    """Bands: a wider gap between groups than between photos; cells fit landscape shoots."""
    from laica.ui.gallery_view import GROUP_HGAP

    lst = grouped.gallery.list

    def rect(key: str):  # noqa: ANN202
        return lst.visualRect(grouped.proxy.index(grouped.proxy.row_of(key), 0))

    assert grouped.gallery.delegate.box_ratio < 0.8  # every sample photo is landscape (3:2)
    inside = rect("a_0001").left() - rect("a_0000").right()
    a_last, b_first = rect("a_0004"), rect("b_0000")
    if a_last.top() == b_first.top():  # same row: the boundary has the extra gap
        assert b_first.left() - a_last.right() >= inside + GROUP_HGAP
    lst.viewport().repaint()
    title = grouped.gallery.delegate.pill_rects["a_0000"]
    assert title.width() > grouped.gallery.delegate.cell_size().width() * 0.5  # the name is not squeezed into one photo


def test_rename_is_kept_when_leaving_the_field(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    select_key(grouped, "a_0001")
    press(qtbot, grouped, Qt.Key.Key_F2)
    edit = grouped.gallery.list.name_editor
    edit.selectAll()
    _type(qtbot, grouped, "Heron")
    grouped.gallery.list.setFocus()  # e.g. a click on the gallery
    QApplication.processEvents()
    assert grouped.grouping.group_of("a_0001").name == "Heron"
    # Enter saves once (no second, empty step when the field then loses focus).
    press(qtbot, grouped, Qt.Key.Key_F2)
    edit.selectAll()
    _type(qtbot, grouped, "Grey heron")
    qtbot.keyClick(edit, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert grouped.grouping.group_of("a_0001").name == "Grey heron"
    press(qtbot, grouped, Qt.Key.Key_Z, MOD)
    assert grouped.grouping.group_of("a_0001").name == "Heron"
    # Leaving without a change does nothing.
    press(qtbot, grouped, Qt.Key.Key_F2)
    grouped.gallery.list.setFocus()
    QApplication.processEvents()
    press(qtbot, grouped, Qt.Key.Key_Z, MOD)
    assert grouped.grouping.group_of("a_0001").name is None


# -- merge selected, new group from selection, right-click menu (follow-up 2026-12-02) -------------


def _select(window: MainWindow, keys: list[str]) -> None:
    from PySide6.QtCore import QItemSelectionModel

    select_key(window, keys[0])
    sm = window.gallery.list.selectionModel()
    for k in keys[1:]:
        sm.select(window.proxy.index(window.proxy.row_of(k), 0), QItemSelectionModel.SelectionFlag.Select)


def test_merge_the_groups_of_the_selection(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    _select(grouped, ["a_0003", "s_0000", "b_0001"])
    press(qtbot, grouped, Qt.Key.Key_J)
    assert shown_groups(grouped) == [EXPECTED[0] + EXPECTED[1] + EXPECTED[2], EXPECTED[3]]
    press(qtbot, grouped, Qt.Key.Key_Z, MOD)
    assert shown_groups(grouped) == EXPECTED
    _select(grouped, ["a_0001"])
    press(qtbot, grouped, Qt.Key.Key_J)  # one group only: nothing to merge
    assert shown_groups(grouped) == EXPECTED and "two groups" in grouped.statusBar().currentMessage()


def test_new_group_from_the_selection(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    _select(grouped, ["a_0003", "a_0004", "b_0000"])
    press(qtbot, grouped, Qt.Key.Key_J, SHIFT)
    groups = shown_groups(grouped)
    assert ("a_0003", "a_0004", "b_0000") in groups
    assert EXPECTED[0][:3] in groups and EXPECTED[1][1:] in groups


def test_right_click_menu(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    from PySide6.QtGui import QContextMenuEvent

    lst = grouped.gallery.list
    shown: list[object] = []
    grouped.show_gallery_menu = lambda pos: shown.append(pos)  # type: ignore[method-assign]
    lst.context_menu_requested.disconnect()
    lst.context_menu_requested.connect(lambda pos: grouped.show_gallery_menu(pos))
    rect = lst.visualRect(grouped.proxy.index(grouped.proxy.row_of("b_0002"), 0))
    ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, rect.center(), lst.viewport().mapToGlobal(rect.center()))
    QApplication.sendEvent(lst.viewport(), ev)
    assert shown and lst.current_key() == "b_0002"  # the right-clicked photo is selected
    menu = grouped.gallery_menu()
    texts = {a.text().split("\t")[0]: a for a in menu.actions() if a.text()}
    for title in ("Open large view", "Keep", "Merge the groups of the selected photos",
                  "New group from the selected photos", "Split group before this photo", "Rename group…"):
        assert title in texts, title
    assert not texts["Merge the groups of the selected photos"].isEnabled()  # one group selected
    texts["Reject the group's unmarked photos"].trigger()
    assert all(grouped.model.item(k).mark.value == "REJECT" for k in EXPECTED[1])
