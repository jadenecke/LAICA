# ruff: noqa: F811 - the shared `grouped` fixture is imported from test_groups
"""Group gallery, rejecting groups and key hints (feature 003 US7)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from laica.core.models import Mark
from laica.ui.main_window import COMPARE_PAGE, MainWindow
from tests.ui.conftest import press
from tests.ui.test_groups import EXPECTED, grouped, select_key  # noqa: F401 - fixture

SHIFT = Qt.KeyboardModifier.ShiftModifier
MOD = Qt.KeyboardModifier.ControlModifier


def rect_of(window: MainWindow, key: str):  # noqa: ANN201
    return window.gallery.list.visualRect(window.proxy.index(window.proxy.row_of(key), 0))


def to_group_gallery(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    press(qtbot, window, Qt.Key.Key_G)
    assert window.gallery.list.group_rows
    QApplication.processEvents()


def mark(window: MainWindow, key: str) -> Mark:
    return window.model.item(key).mark


def test_each_group_starts_its_own_row(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    to_group_gallery(qtbot, grouped)
    assert grouped.store.get_bool("view.group_gallery")
    lst = grouped.gallery.list
    firsts = [g[0] for g in EXPECTED]
    lefts = {rect_of(grouped, k).left() for k in firsts}
    assert len(lefts) == 1  # every group begins in the first column
    for prev, nxt in zip(EXPECTED, EXPECTED[1:], strict=False):
        assert rect_of(grouped, nxt[0]).top() > max(rect_of(grouped, k).bottom() for k in prev)
    assert [h.group_id for h in lst.header_rects()] == [grouped.grouping.group_of(g[0]).id for g in EXPECTED]
    # Back to the gallery: one flowing grid again.
    press(qtbot, grouped, Qt.Key.Key_G)
    assert not lst.group_rows
    assert rect_of(grouped, "b_0000").top() == rect_of(grouped, "a_0004").top() or \
        rect_of(grouped, "b_0000").left() != rect_of(grouped, "a_0000").left()


def test_rows_regrid_with_size_and_width(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    to_group_gallery(qtbot, grouped)
    a = EXPECTED[0]
    one_row = rect_of(grouped, a[0]).top() == rect_of(grouped, a[-1]).top()
    grouped.gallery.set_thumb_size(512)
    QApplication.processEvents()
    assert rect_of(grouped, a[-1]).top() > rect_of(grouped, a[0]).top()  # the burst wraps now
    assert rect_of(grouped, "b_0000").left() == rect_of(grouped, "a_0000").left()
    grouped.gallery.set_thumb_size(96)
    QApplication.processEvents()
    assert rect_of(grouped, a[0]).top() == rect_of(grouped, a[-1]).top() or not one_row


def test_reject_unmarked_and_whole_group(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    grouped.store.set_setting("auto_advance", "false")
    select_key(grouped, "a_0002")
    press(qtbot, grouped, Qt.Key.Key_P)
    press(qtbot, grouped, Qt.Key.Key_X, SHIFT)
    assert mark(grouped, "a_0002") is Mark.KEEP
    assert all(mark(grouped, k) is Mark.REJECT for k in EXPECTED[0] if k != "a_0002")
    assert all(mark(grouped, k) is Mark.NONE for k in EXPECTED[1])  # other groups untouched
    press(qtbot, grouped, Qt.Key.Key_Z, MOD)  # one step
    assert all(mark(grouped, k) is Mark.NONE for k in EXPECTED[0] if k != "a_0002")
    press(qtbot, grouped, Qt.Key.Key_X, MOD | SHIFT)
    assert all(mark(grouped, k) is Mark.REJECT for k in EXPECTED[0])  # the kept one too


def test_group_gallery_moves_on_after_rejecting_the_rest(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    to_group_gallery(qtbot, grouped)
    grouped.store.set_setting("auto_advance", "true")
    select_key(grouped, "a_0001")
    press(qtbot, grouped, Qt.Key.Key_P)  # auto-advance moves to a_0002
    press(qtbot, grouped, Qt.Key.Key_X, SHIFT)
    assert grouped.gallery.list.current_key() == "b_0000"


def test_header_buttons(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    to_group_gallery(qtbot, grouped)
    lst = grouped.gallery.list
    lst.viewport().repaint()
    gid = grouped.grouping.group_of("b_0000").id
    buttons = {action: r for r, g, action in lst._button_rects if g == gid}
    assert set(buttons) == {"compare", "reject_rest", "reject_all"}
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     buttons["reject_rest"].center())
    assert all(mark(grouped, k) is Mark.REJECT for k in EXPECTED[1])
    press(qtbot, grouped, Qt.Key.Key_Z, MOD)
    lst.viewport().repaint()
    buttons = {action: r for r, g, action in lst._button_rects if g == gid}
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     buttons["compare"].center())
    assert grouped.stack.currentIndex() == COMPARE_PAGE
    assert grouped.compare.session.candidates == list(EXPECTED[1])


def test_a_sorted_out_section_is_headed_by_its_reason(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    keys = list(EXPECTED[1])
    gid = "rejects:ACCIDENTAL"
    grouped.model.set_section(keys, {k: (gid, "Accidental shot", len(keys), False) for k in keys}, {})
    to_group_gallery(qtbot, grouped)
    lst = grouped.gallery.list
    assert gid in [h.group_id for h in lst.header_rects()]
    title, detail = grouped._group_header_text(gid)
    assert title == "Accidental shot"
    assert detail.startswith(f"{len(keys)} photos")
    grouped.store.set_setting("auto_advance", "false")
    grouped.on_group_header_action(gid, "reject_rest")
    assert all(mark(grouped, k) is Mark.REJECT for k in keys)
    assert all(mark(grouped, k) is Mark.NONE for k in EXPECTED[0])


def test_visible_thumbnails_follow_the_rows(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    to_group_gallery(qtbot, grouped)
    grouped.gallery.set_thumb_size(512)
    QApplication.processEvents()
    lst = grouped.gallery.list
    lst.verticalScrollBar().setValue(lst.verticalScrollBar().maximum())
    QApplication.processEvents()
    visible = set(lst.visible_keys())
    vp = lst.viewport().rect()
    on_screen = {k for g in EXPECTED for k in g if rect_of(grouped, k).intersects(vp)}
    assert on_screen and on_screen <= visible


def test_key_hints_follow_the_situation(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    hints = grouped.key_hints
    assert hints.isVisible() and hints.situation == "gallery"
    assert "Merge" in hints.text()
    to_group_gallery(qtbot, grouped)
    assert hints.situation == "groups" and "Reject the whole group" in hints.text()
    grouped.open_loupe()
    assert hints.situation == "loupe"
    press(qtbot, grouped, Qt.Key.Key_C)
    assert hints.situation == "compare"
    press(qtbot, grouped, Qt.Key.Key_H)
    assert not hints.isVisible() and not grouped.store.get_bool("view.key_hints")
    press(qtbot, grouped, Qt.Key.Key_H)
    assert hints.isVisible()
    stack = grouped.stack
    assert hints.x() < 40 and hints.geometry().bottom() > stack.height() - 40  # bottom-left


def test_rename_in_the_group_gallery_and_from_the_large_view(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001
    from laica.ui.main_window import GALLERY_PAGE

    to_group_gallery(qtbot, grouped)
    select_key(grouped, "b_0001")
    press(qtbot, grouped, Qt.Key.Key_F2)
    lst = grouped.gallery.list
    header = next(h for h in lst.header_rects() if h.group_id == grouped.grouping.group_of("b_0001").id)
    assert lst.name_editor.isVisible()
    assert lst.name_editor.geometry().intersects(header.rect.translated(0, -lst.verticalOffset()))
    qtbot.keyClick(lst.name_editor, Qt.Key.Key_Escape)
    assert not lst.name_editor.isVisible()
    grouped.open_loupe()
    press(qtbot, grouped, Qt.Key.Key_F2)  # the large view has no title: back to the gallery
    assert grouped.stack.currentIndex() == GALLERY_PAGE and lst.name_editor.hasFocus()
    lst.name_editor.selectAll()
    for ch in "Person":
        qtbot.keyClick(lst.name_editor, ch)
    qtbot.keyClick(lst.name_editor, Qt.Key.Key_Return)
    assert grouped.grouping.group_of("b_0001").name == "Person"


def test_double_click_on_a_header_renames_the_group(qtbot, grouped: MainWindow) -> None:  # noqa: ANN001, F811
    to_group_gallery(qtbot, grouped)
    lst = grouped.gallery.list
    lst.viewport().repaint()
    gid = grouped.grouping.group_of("b_0000").id
    header = next(h for h in lst.header_rects() if h.group_id == gid)
    r = header.rect.translated(-lst.horizontalOffset(), -lst.verticalOffset())
    QTest.mouseDClick(lst.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                      QPoint(r.left() + 30, r.center().y()))
    assert lst.name_editor.isVisible() and lst.name_editor.group_id == gid
    qtbot.keyClick(lst.name_editor, Qt.Key.Key_Escape)
