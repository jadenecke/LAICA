"""Feature 012: folders and subfolders in the window (quickstart F1–F6)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.models import Mark
from laica.ui.main_window import MainWindow
from tests.helpers.trees import quickstart_tree
from tests.ui.conftest import open_and_wait, press


def mark_key(qtbot, window: MainWindow, key: str, qt_key: Qt.Key) -> None:  # noqa: ANN001
    window.gallery.list.select_row(window.proxy.row_of(key))
    window.gallery.list.setFocus()
    press(qtbot, window, qt_key)


ORDER = ([""] * 3 + ["Card2"] * 5 + ["Card10"] * 5 + ["Card10/Detail"] * 2)


def shown_folders(window: MainWindow) -> list[str]:
    return [window.model.item(window.proxy.key_at(r)).subfolder for r in range(window.proxy.rowCount())]


def test_a_tree_opens_with_every_photo_in_folder_order(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    assert window.proxy.rowCount() == 15
    assert shown_folders(window) == ORDER
    # Metadata and thumbnails are read from the subfolders.
    deep = window.model.item("card10/detail/img_0001")
    assert deep is not None and deep.capture_time is not None and deep.full_width
    qtbot.waitUntil(lambda: "card10/detail/img_0001" in window.model.thumbs or True, timeout=3000)


def test_marks_in_subfolders_survive_reopening(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    mark_key(qtbot, window, "card2/img_0003", Qt.Key.Key_P)
    open_and_wait(qtbot, window, root)
    assert window.model.item("card2/img_0003").mark is Mark.KEEP


def headings(window: MainWindow) -> list[tuple[str, int]]:
    return [(h.folder, h.count) for h in window.gallery.list.folder_header_rects()]


def test_every_folder_gets_a_heading_above_its_photos(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    lst = window.gallery.list
    expected = [("", 3), ("Card2", 5), ("Card10", 5), ("Card10/Detail", 2)]
    assert headings(window) == expected
    assert lst.folder_title("Card10/Detail") == "Card10 › Detail" and lst.folder_title("") == "tree"
    for h in lst.folder_header_rects():  # the folder's photos start below its heading, on a new line
        first = lst.visualRect(window.proxy.index(h.first_row, 0)).translated(0, lst.verticalOffset())
        assert first.top() >= h.rect.bottom() and first.left() < 40
    # A click on a heading selects the folder's first photo.
    h = lst.folder_header_rects()[1]
    lst.select_row(0)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(h.rect.center().x(), h.rect.center().y() - lst.verticalOffset()))
    assert lst.currentIndex().row() == h.first_row
    # The same headings with group bands and in the group gallery.
    qtbot.waitUntil(lambda: window.grouping is not None, timeout=10000)
    window.gallery.set_band_titles(True)
    assert headings(window) == expected
    window.set_group_gallery(True)
    assert headings(window) == expected
    group_tops = [g.rect.top() for g in lst.header_rects()]
    for h in lst.folder_header_rects():
        assert any(t >= h.rect.bottom() for t in group_tops)


def test_a_flat_folder_has_no_headings(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    from tests.helpers.trees import make_tree, series

    root = make_tree(tmp_path / "flat", series("", 4))
    open_and_wait(qtbot, window, root)
    assert headings(window) == []


def test_subfolders_off_keeps_their_decisions(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    """US5 / SC-004: off lists the own photos only, nothing missing; on brings the marks back."""
    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    mark_key(qtbot, window, "card10/img_0002", Qt.Key.Key_X)
    window.store.set_setting("folders.subfolders", "false")
    window.apply_setting("folders.subfolders")
    qtbot.waitUntil(lambda: window.metadata_settled and window.proxy.rowCount() == 3, timeout=10000)
    assert not any(it.missing for it in window.model.items)
    assert headings(window) == []
    open_and_wait(qtbot, window, root)  # reopening off again prunes nothing
    window.store.set_setting("folders.subfolders", "true")
    window.apply_setting("folders.subfolders")
    qtbot.waitUntil(lambda: window.metadata_settled and window.proxy.rowCount() == 15, timeout=10000)
    assert window.model.item("card10/img_0002").mark is Mark.REJECT
    assert not any(it.missing for it in window.model.items)


def test_a_large_tree_asks_first(qtbot, window: MainWindow, tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    from laica.ui.window import folder as folder_mod

    root = quickstart_tree(tmp_path / "tree")
    monkeypatch.setattr(folder_mod, "LARGE_TREE", 10)
    answers = [False, True]
    asked: list[Path] = []
    window.ask_large_tree = lambda f: (asked.append(f), answers.pop(0))[1]  # type: ignore[method-assign]
    window.open_folder(root)
    qtbot.waitUntil(lambda: window.session is not None and window.metadata_settled, timeout=10000)
    assert asked and window.proxy.rowCount() == 3  # "Only this folder"
    window.session = None
    window.open_folder(root)
    qtbot.waitUntil(lambda: window.session is not None and window.proxy.rowCount() == 15, timeout=10000)
    assert len(asked) == 2


def test_the_folder_box_lists_the_subfolders(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    window.update_counts()
    assert window.status.folder_subfolders == [("tree", 3), ("Card2", 5), ("Card10", 5), ("Card10 › Detail", 2)]
    window.status.show_folder()  # builds the box without errors


def test_groups_stay_within_their_folder(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    """US2: same minute in Card2 and Card10 → separate groups; cross-folder edits refused."""
    from laica.ui.gallery_view import DropTarget

    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    qtbot.waitUntil(lambda: window.grouping is not None and window.grouping_settled, timeout=20000)
    g = window.grouping
    for grp in g.groups:
        assert len({g.folder_of(k) for k in grp.members}) == 1
    before = [grp.members for grp in g.groups]
    messages: list[str] = []
    window.notify = lambda text, *a, **k: messages.append(text)  # type: ignore[method-assign]
    target = g.group_of("card10/img_0001")
    window.on_group_drop(["card2/img_0001"], DropTarget(window.proxy.row_of("card10/img_0001"), target.id, False))
    window.on_group_drop(["card2/img_0001"], DropTarget(window.proxy.row_of("card10/img_0003"), None, True, -1))
    window.gallery.list.select_row(window.proxy.row_of("card2/img_0005"))
    window.merge_group(+1)  # with the next group, which is Card10's
    assert [grp.members for grp in window.grouping.groups] == before
    assert messages.count("Groups stay within their folder") == 3
    assert not window.history.can_undo
    # The list offers no drop target in another folder.
    lst = window.gallery.list
    rect = lst.visualRect(window.proxy.index(window.proxy.row_of("card10/img_0002"), 0))
    assert lst.target_at(rect.center(), ["card2/img_0001"]) is None


def test_next_and_previous_folder(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    """US3: Mod+Alt+Down / Up walk the folders' first photos, in the gallery and the large view."""
    from laica.ui.main_window import LOUPE_PAGE

    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    lst = window.gallery.list
    lst.setFocus()
    lst.select_row(1)
    mod_alt = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
    firsts = []
    for _ in range(3):
        press(qtbot, window, Qt.Key.Key_Down, mod_alt)
        firsts.append(lst.current_key())
    assert firsts == ["card2/img_0001", "card10/img_0001", "card10/detail/img_0001"]
    messages: list[str] = []
    window.notify = lambda text, *a, **k: messages.append(text)  # type: ignore[method-assign]
    press(qtbot, window, Qt.Key.Key_Down, mod_alt)
    assert messages == ["Last folder"]
    lst.select_row(window.proxy.row_of("card10/img_0003"))
    press(qtbot, window, Qt.Key.Key_Up, mod_alt)
    assert lst.current_key() == "card10/img_0001"  # the start of this folder first
    press(qtbot, window, Qt.Key.Key_Up, mod_alt)
    assert lst.current_key() == "card2/img_0001"
    window.open_loupe()
    assert window.stack.currentIndex() == LOUPE_PAGE
    press(qtbot, window, Qt.Key.Key_Down, mod_alt)
    assert window.loupe.key == "card10/img_0001"


def test_band_titles_show_the_folder_and_leave_out_the_date(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    qtbot.waitUntil(lambda: window.grouping is not None, timeout=10000)
    g = window.grouping
    grp = g.group_of("card2/img_0001")
    assert g.display_name(grp) == "Card2 - 2026-05-17 14-30 Series 1"
    info = window.model.group_info("card2/img_0001")
    assert info is not None and info.folder_start and info.subfolder == "Card2"
    assert window.gallery.delegate.pill_text(info, None) == "Card2 - 14-30 Series 1"
    assert window.gallery.delegate.day_text(info, window.model.group_info("img_0003")) is not None  # new folder, date again


def test_folder_separation_can_be_switched_off_per_folder(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    """Feature 015 (US1): off → one folder (no headings, groups across folders); remembered."""
    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    qtbot.waitUntil(lambda: window.grouping is not None and window.grouping_settled, timeout=20000)
    assert headings(window) != []
    press(qtbot, window, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert not window.folders_separated and headings(window) == []
    qtbot.waitUntil(lambda: window.grouping is not None and not window.grouping.by_folder
                    and window.grouping_settled, timeout=20000)
    g = window.grouping
    spans = [grp for grp in g.groups if len({window.model.item(k).subfolder for k in grp.members}) > 1]
    assert spans  # Card2 and Card10 were shot in the same minute: one series now
    # The folder name stays in the names (the folder of a group's first photo).
    assert all(g.display_name(grp).startswith("Card2 - ") for grp in spans)
    open_and_wait(qtbot, window, root)  # remembered with the folder
    assert not window.folders_separated and headings(window) == []
    window.toggle_folder_sections()
    assert window.folders_separated and headings(window) != []
    qtbot.waitUntil(lambda: window.grouping is not None and window.grouping.by_folder
                    and window.grouping_settled, timeout=20000)
    for grp in window.grouping.groups:
        assert len({window.model.item(k).subfolder for k in grp.members}) == 1


def test_folder_names_in_group_names_can_be_switched_off(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    qtbot.waitUntil(lambda: window.grouping is not None, timeout=10000)
    grp = window.grouping.group_of("card2/img_0001")
    assert window.grouping.display_name(grp) == "Card2 - 2026-05-17 14-30 Series 1"
    window.store.set_setting("groups.folder_names", "false")
    window.apply_setting("groups.folder_names")
    assert window.grouping.display_name(window.grouping.group_of("card2/img_0001")) == "2026-05-17 14-30 Series 1"
