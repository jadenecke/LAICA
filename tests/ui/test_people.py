"""People in the window (feature 005): consent (T014), People section (T017), person filter
(T025), library and deletion (T031), recognition across folders (T037), face frames (T041).

Real faces cannot be generated, so the tests store faces made of synthetic descriptions in the
people database before a folder is opened (with the photos' real signatures); everything after
detection runs as in the app.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.faces import FilterMode
from laica.core.models import Face, FaceState
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from laica.ui.main_window import LOUPE_PAGE, MainWindow
from tests.helpers.face_vectors import faces, person, to_bytes
from tests.helpers.makernotes import fuji, fuji_series
from tests.ui.conftest import open_and_wait, press, send_key

SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier
MOD = Qt.KeyboardModifier.ControlModifier
T0 = datetime(2026, 12, 1, 14, 0, 0)


def photos(tmp_path: Path, name: str, n: int, start: datetime = T0) -> Path:
    """``n`` photos one minute apart (separate groups, no stacks)."""
    return fuji_series(tmp_path / name, [(f"IMG{i:03d}", start + timedelta(minutes=i), fuji(), None)
                                         for i in range(n)])


def seed(window: MainWindow, folder: Path, who: dict[int, list[int]], seed_base: int = 0) -> dict[int, list[int]]:
    """Store faces before opening: photo index → person numbers in it (synthetic faces of
    ``person(seed_base + p)``). Every photo counts as analysed."""
    items = sorted(scan_folder(folder), key=lambda it: it.base_key)
    store = window.people.store
    store.set_setting("faces.consent", "given")
    key = SessionStore.key(folder)
    rng_seed = 0
    results = []
    for i, it in enumerate(items):
        found = []
        for p in who.get(i, []):
            rng_seed += 1
            v = faces(person(seed_base + p), 1, seed=rng_seed)[0]
            found.append(Face(0, key, it.base_key, it.signature, (0.1 + 0.3 * len(found), 0.2, 0.2, 0.3),
                              (0.2,) * 10, 0.95, to_bytes(v), None))
        results.append((it.base_key, it.signature, found))
    store.add_analysis(key, results, 1)
    return who


def opened(qtbot, window: MainWindow, folder: Path) -> None:  # noqa: ANN001
    window._consent_override = True  # noqa: SLF001
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.people.folder == SessionStore.key(folder), timeout=5000)
    QApplication.processEvents()


def rows(window: MainWindow) -> list[tuple[str, int]]:
    return [(r.title, r.photos) for r in window.sidebar.people.rows]


def wait_saved(window: MainWindow) -> None:
    window._persist_queue.submit(lambda: None).result()  # noqa: SLF001
    QApplication.processEvents()


THREE = {0: [1], 1: [1], 2: [1, 2], 3: [2], 4: [2, 3], 5: [3], 6: [3], 7: []}


# -- consent (T014) ---------------------------------------------------------------------------


def test_declining_means_no_analysis(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 4)
    window._consent_override = False  # noqa: SLF001
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.people.store.consent == "declined", timeout=10000)
    assert window.people.store.enabled is False
    assert window.people.store.analysed(SessionStore.key(folder)) == {}
    assert "off" in window.sidebar.people.note.text()


def test_allowing_analyses_every_photo(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 4)
    window._consent_override = True  # noqa: SLF001
    open_and_wait(qtbot, window, folder)
    key = SessionStore.key(folder)
    qtbot.waitUntil(lambda: len(window.people.store.analysed(key)) == 4, timeout=30000)
    assert window.people.store.consent == "given"
    assert window.people.faces == {}  # generated photos contain no faces
    qtbot.waitUntil(lambda: "No faces found" in window.sidebar.people.note.text(), timeout=5000)


# -- People section (T017) ---------------------------------------------------------------------


def test_clusters_name_merge_ignore_undo(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    assert rows(window) == [("Unnamed person 1", 3), ("Unnamed person 2", 3), ("Unnamed person 3", 3)]
    press(qtbot, window, Qt.Key.Key_P, SHIFT)  # Shift+P: into the People list
    assert window.sidebar.people.has_focus_within()
    window._name_override = "Anna"  # noqa: SLF001
    press(qtbot, window, Qt.Key.Key_F2)
    wait_saved(window)
    assert rows(window)[0] == ("Anna", 3) and window.people.store.person_by_name("anna") is not None
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    assert ("Anna", 3) not in rows(window) and len(rows(window)) == 3
    press(qtbot, window, Qt.Key.Key_Z, MOD | SHIFT)  # redo
    assert rows(window)[0] == ("Anna", 3)
    # M: merge the next row (Unnamed person 2) into Anna; Delete ignores the last cluster.
    window.sidebar.people.select_key(window.sidebar.people.rows[0].key)
    press(qtbot, window, Qt.Key.Key_M)
    assert rows(window)[0] == ("Anna", 5)
    window.sidebar.people.select_key(window.sidebar.people.rows[-1].key)
    press(qtbot, window, Qt.Key.Key_Delete)
    assert [t for t, _ in rows(window)] == ["Anna"]
    press(qtbot, window, Qt.Key.Key_Escape)
    assert not window.sidebar.people.has_focus_within()


def test_highlight_follows_the_current_photo(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    window.gallery.list.select_row(window.proxy.row_of("img002"))  # persons 1 and 2
    QApplication.processEvents()
    keys = {r.key for r in window.sidebar.people.rows[:2]}
    assert window.sidebar.people._highlight == keys  # noqa: SLF001


# -- person filter (T025) -----------------------------------------------------------------------


def test_filter_by_person_together_either(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    sec = window.sidebar.people
    press(qtbot, window, Qt.Key.Key_P, SHIFT)
    sec.select_key(sec.rows[0].key)
    press(qtbot, window, Qt.Key.Key_Return)  # person 1
    assert window.proxy.visible_keys() == ["img000", "img001", "img002"]
    sec.select_key(sec.rows[1].key)
    press(qtbot, window, Qt.Key.Key_Return, SHIFT)  # together with person 2
    assert window.proxy.visible_keys() == ["img002"]
    window._set_person_filter(None)  # noqa: SLF001
    sec.select_key(sec.rows[0].key)
    press(qtbot, window, Qt.Key.Key_Return)
    sec.select_key(sec.rows[2].key)
    press(qtbot, window, Qt.Key.Key_Return, ALT)  # either person 3
    assert window.proxy.person_filter is not None and window.proxy.person_filter.mode is FilterMode.ANY
    assert window.proxy.visible_keys() == ["img000", "img001", "img002", "img004", "img005", "img006"]
    press(qtbot, window, Qt.Key.Key_Escape)  # leave the list
    press(qtbot, window, Qt.Key.Key_Escape)  # clear the filters
    assert window.proxy.person_filter is None and len(window.proxy.visible_keys()) == 8
    press(qtbot, window, Qt.Key.Key_9, MOD)  # Mod+9: the last person filter again
    assert window.proxy.person_filter is not None
    press(qtbot, window, Qt.Key.Key_9, MOD)
    assert window.proxy.person_filter is None


def test_find_person_by_typing(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    window.people.name(window.sidebar.people.rows[0].key, "Anna Maier")
    window._find_override = ("mai", None)  # noqa: SLF001
    press(qtbot, window, Qt.Key.Key_F, MOD)
    assert window.proxy.visible_keys() == ["img000", "img001", "img002"]
    # The groups joined the library as "Unnamed person 1-3"; naming one keeps the others' numbers.
    window._find_override = ("unnamed person 2", FilterMode.ANY)  # noqa: SLF001
    press(qtbot, window, Qt.Key.Key_F, MOD)
    assert window.proxy.visible_keys() == ["img000", "img001", "img002", "img003", "img004"]


# -- library and deletion (T031) ----------------------------------------------------------------


def test_library_delete_and_clear_all(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    window.people.name(window.sidebar.people.rows[0].key, "Annabelle")
    window.people.name(window.sidebar.people.rows[1].key, "Bertrand")
    wait_saved(window)
    from laica.ui.person_library import PersonLibraryDialog

    window._confirm_override = True  # noqa: SLF001
    dialog = PersonLibraryDialog(window, window.people)
    names = [dialog.persons.item(i).text().split("\n")[0] for i in range(dialog.persons.count())]
    assert names == ["Annabelle", "Bertrand", "Unnamed person 3"]  # the third group joined unnamed
    dialog.persons.setCurrentRow(0)
    assert dialog.folders.count() == 1 and str(folder.name) in dialog.folders.item(0).text()
    dialog.delete_current()
    assert "Annabelle deleted" in dialog.last_report
    assert window.people.store.person_by_name("Annabelle") is None
    assert "Annabelle" not in [t for t, _ in rows(window)]
    raw = b"".join(p.read_bytes() for p in window.people.store.path.parent.glob("people.sqlite3*"))
    assert b"Annabelle" not in raw  # gone from the file and its WAL (secure_delete)
    dialog.clear_all()
    assert window.people.store.persons() == [] and window.people.faces == {}
    raw = b"".join(p.read_bytes() for p in window.people.store.path.parent.glob("people.sqlite3*"))
    assert b"Bertrand" not in raw
    dialog.close()


def test_library_opens_a_folder_filtered(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    a = photos(tmp_path, "a", 8)
    b = photos(tmp_path, "b", 4, T0 + timedelta(days=1))
    seed(window, a, THREE)
    seed(window, b, {0: [1], 2: [1]})
    opened(qtbot, window, a)
    window.people.name(window.sidebar.people.rows[0].key, "Anna")
    wait_saved(window)
    # Mark Anna in folder b too (as if named there), then open b from the library.
    store = window.people.store
    anna = store.person_by_name("Anna")
    assert anna is not None
    from dataclasses import replace

    fb = store.faces(SessionStore.key(b))
    store.save_faces([replace(f, state=FaceState.NAMED, person_id=anna.id) for f in fb])
    from laica.ui.person_library import PersonLibraryDialog

    dialog = PersonLibraryDialog(window, window.people)
    dialog.persons.setCurrentRow(0)
    folders = [dialog.folders.item(i).text() for i in range(dialog.folders.count())]
    assert len(folders) == 2
    from laica.ui.person_library import FolderRole

    row = next(i for i in range(dialog.folders.count())
               if dialog.folders.item(i).data(FolderRole) == SessionStore.key(b))
    dialog.folders.setCurrentRow(row)
    window._pending_person_filter = anna.id  # noqa: SLF001  (what open_person_library does)
    window.open_folder(b)
    qtbot.waitUntil(lambda: window.session is not None and window.session.folder_path == b.resolve(), timeout=10000)
    qtbot.waitUntil(lambda: window.proxy.person_filter is not None, timeout=5000)
    assert window.proxy.visible_keys() == ["img000", "img002"]
    dialog.close()


# -- recognition across folders (T037) ------------------------------------------------------------


def test_known_person_is_suggested_in_another_folder(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    a = photos(tmp_path, "a", 8)
    b = photos(tmp_path, "b", 5, T0 + timedelta(days=1))
    seed(window, a, THREE)
    seed(window, b, {0: [1], 1: [9], 3: [1]}, seed_base=0)  # Anna twice, a stranger (person 9)
    opened(qtbot, window, a)
    window.people.name(window.sidebar.people.rows[0].key, "Anna")
    wait_saved(window)
    opened(qtbot, window, b)
    anna = window.people.store.person_by_name("Anna")
    assert anna is not None
    states = {f.item: (f.state, f.person_id) for f in window.people.faces.values()}
    assert states["img000"] == (FaceState.SUGGESTED, anna.id) and states["img003"] == (FaceState.SUGGESTED, anna.id)
    assert states["img001"][0] is FaceState.UNNAMED
    assert rows(window)[0] == ("Anna", 2) and window.sidebar.people.rows[0].suggested == 2
    window.filter_by_person(anna.id)
    assert window.proxy.visible_keys() == ["img000", "img003"]  # suggestions count (clarification)
    window._set_person_filter(None)  # noqa: SLF001
    window.gallery.list.select_row(window.proxy.row_of("img000"))
    press(qtbot, window, Qt.Key.Key_Y)  # confirm in this photo
    assert window.people.faces[next(f.id for f in window.people.faces.values() if f.item == "img000")].state \
        is FaceState.CONFIRMED
    window.gallery.list.select_row(window.proxy.row_of("img003"))
    window.reject_people_here()  # not this person
    f3 = next(f for f in window.people.faces.values() if f.item == "img003")
    assert f3.state is FaceState.UNNAMED and (f3.id, anna.id) in window.people.rejections
    wait_saved(window)
    # The rejection is remembered after reopening.
    window.open_folder(a)
    qtbot.waitUntil(lambda: window.people.folder == SessionStore.key(a), timeout=10000)
    opened(qtbot, window, b)
    f3 = next(f for f in window.people.faces.values() if f.item == "img003")
    assert f3.state is FaceState.UNNAMED


# -- face frames (T041) -------------------------------------------------------------------------


def test_face_frames_in_the_large_view(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    window.people.name(window.sidebar.people.rows[0].key, "Anna")
    window.gallery.list.select_row(window.proxy.row_of("img002"))
    window.open_loupe()
    assert window.stack.currentIndex() == LOUPE_PAGE
    press(qtbot, window, Qt.Key.Key_F, SHIFT)
    window.loupe.repaint()
    assert len(window.loupe.face_rects) == 2
    labels = [lab for _id, _box, lab, _st in window._face_frames("img002")]  # noqa: SLF001
    assert "Anna" in labels and any(lab.startswith("Unnamed person") for lab in labels)
    fid = next(i for i, _b, lab, _s in window._face_frames("img002") if lab != "Anna")  # noqa: SLF001
    window._name_override = "Ben"  # noqa: SLF001
    window.face_action(fid, "name")
    pid = window.people.faces[fid].person_id
    assert pid is not None and window.people.persons[pid].name == "Ben"


def test_person_badge_on_thumbnails(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    window.people.name(window.sidebar.people.rows[0].key, "Anna")
    window.people.name(window.sidebar.people.rows[1].key, "Ben")
    window.gallery.list.viewport().repaint()
    badges = window.gallery.delegate.people_badges
    assert badges.get("img002") == "◉2" and badges.get("img000") == "◉1" and "img007" not in badges


# -- groups join the library; right-click menu; forgetting ---------------------------------------


def test_groups_join_the_library_with_placeholder_names(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    wait_saved(window)
    assert sorted(p.name for p in window.people.store.persons()) == [
        "Unnamed person 1", "Unnamed person 2", "Unnamed person 3"]
    assert all(r.is_person for r in window.sidebar.people.rows)
    assert all(window.people.store.examples().get(p.id) for p in window.people.store.persons())


def test_forget_twice_in_a_row_and_undo(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    press(qtbot, window, Qt.Key.Key_P, SHIFT)
    window.sidebar.people.list.setCurrentRow(1)
    press(qtbot, window, Qt.Key.Key_Backspace)  # the selection moves to the row now in its place
    assert [t for t, _ in rows(window)] == ["Unnamed person 1", "Unnamed person 3"]
    assert window.sidebar.people.current_key() is not None
    press(qtbot, window, Qt.Key.Key_Backspace)
    assert [t for t, _ in rows(window)] == ["Unnamed person 1"]
    wait_saved(window)
    assert [p.name for p in window.people.store.persons()] == ["Unnamed person 1"]  # forgotten
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    wait_saved(window)
    assert [t for t, _ in rows(window)] == ["Unnamed person 1", "Unnamed person 3"]
    assert sorted(p.name for p in window.people.store.persons()) == ["Unnamed person 1", "Unnamed person 3"]


def test_named_person_is_not_forgotten_by_ignoring(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    window.people.name(window.sidebar.people.rows[0].key, "Anna")
    window.sidebar.people.select_key(window.sidebar.people.rows[0].key)
    window.people.ignore(window.sidebar.people.current_key() or "")
    wait_saved(window)
    assert "Anna" not in [t for t, _ in rows(window)]
    assert window.people.store.person_by_name("Anna") is not None


def test_people_right_click_menu(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    window.sidebar.people.list.setCurrentRow(0)
    titles = [a.text().split("\t")[0] for a in window.people_menu().actions() if a.text()]
    assert {"Name…", "Forget these faces", "Merge with the next person", "Person library…"} <= set(titles)
    name = next(a for a in window.people_menu().actions() if a.text().startswith("Name…"))
    window._name_override = "Clara"  # noqa: SLF001
    name.trigger()
    wait_saved(window)
    assert rows(window)[0] == ("Clara", 3)
    window.sidebar.people.select_key(window.sidebar.people.rows[0].key)
    titles = [a.text().split("\t")[0] for a in window.people_menu().actions() if a.text()]
    assert "Rename…" in titles and "Ignore these faces" in titles


def test_library_rename_shows_the_new_name(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    wait_saved(window)
    from laica.ui.person_library import PersonLibraryDialog

    dialog = PersonLibraryDialog(window, window.people)
    dialog.persons.setCurrentRow(0)
    window._name_override = "Dora"  # noqa: SLF001
    dialog.rename_current()
    names = [dialog.persons.item(i).text().split("\n")[0] for i in range(dialog.persons.count())]
    assert "Dora" in names and dialog.last_report == "Renamed to Dora"
    dialog.close()
    QApplication.processEvents()
    assert "Dora" in [t for t, _ in rows(window)]


def test_merge_selected_people_in_one_step(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    window.people.name(window.sidebar.people.rows[2].key, "Anna")  # "Unnamed person 3" → Anna
    sec = window.sidebar.people
    press(qtbot, window, Qt.Key.Key_P, SHIFT)
    for i in range(sec.list.count()):
        sec.list.item(i).setSelected(True)
    sec.list.setCurrentRow(0, sec.list.selectionModel().SelectionFlag.NoUpdate)
    assert len(sec.selected_keys()) == 3
    titles = [a.text().split("\t")[0] for a in window.people_menu().actions() if a.text()]
    assert "Merge 3 people into one" in titles
    press(qtbot, window, Qt.Key.Key_M, SHIFT)
    wait_saved(window)
    assert rows(window) == [("Anna", 7)]  # the user's name wins over the placeholders
    assert [p.name for p in window.people.store.persons()] == ["Anna"]
    press(qtbot, window, Qt.Key.Key_Z, MOD)  # one step undoes it all
    wait_saved(window)
    assert sorted(t for t, _ in rows(window)) == ["Anna", "Unnamed person 1", "Unnamed person 2"]


def test_drop_rows_onto_a_row_merges_them(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    keys = [r.key for r in window.sidebar.people.rows]
    window.sidebar.people.list.merge_dropped.emit([keys[1]], keys[0])  # what a drop reports
    wait_saved(window)
    assert [t for t, _ in rows(window)] == ["Unnamed person 1", "Unnamed person 3"]
    assert rows(window)[0] == ("Unnamed person 1", 5)


def test_ctrl_click_selects_more_people_on_macos(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    import sys

    import pytest

    if sys.platform != "darwin":
        pytest.skip("Ctrl+click is a right-click only on macOS")
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    lst = window.sidebar.people.list
    lst.setCurrentRow(0)
    menus: list[str] = []
    window.sidebar.people.menu_requested.connect(lambda key, _pos: menus.append(key))
    ctrl = Qt.KeyboardModifier.MetaModifier  # the physical Ctrl key on macOS
    for row in (1, 2):
        pos = lst.visualItemRect(lst.item(row)).center()
        qtbot.mousePress(lst.viewport(), Qt.MouseButton.LeftButton, ctrl, pos)
        qtbot.mouseRelease(lst.viewport(), Qt.MouseButton.LeftButton, ctrl, pos)
    assert len(window.sidebar.people.selected_keys()) == 3 and menus == []


def test_library_shows_everything_stored_about_a_person(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    window.people.name(window.sidebar.people.rows[0].key, "Anna")
    wait_saved(window)
    from laica.ui.person_library import PersonLibraryDialog

    window._confirm_override = True  # noqa: SLF001
    dialog = PersonLibraryDialog(window, window.people)
    dialog.persons.setCurrentRow(0)
    dialog.show_data()
    text = dialog.last_data
    assert text.startswith("PERSON  Anna") and "given by you" in text
    assert "EXAMPLE FACES  3" in text and "FACES IN FOLDERS  3 in 1 folder" in text
    assert text.count("named by you") == 3 and "no picture is kept" in text
    assert len([line for line in text.splitlines() if line.startswith("      ") and "+" in line]) >= 3 * 16
    dialog.close()


# -- the "Sort people" board -------------------------------------------------------------------


def board(window: MainWindow):  # noqa: ANN201
    from laica.ui.people_board import PeopleBoardDialog

    dialog = PeopleBoardDialog(window, window.people, window._name_prompt, window._menu_add)  # noqa: SLF001
    window._board_dialog = dialog  # noqa: SLF001
    window.registry.attach(dialog)
    dialog.show()
    QApplication.processEvents()
    return dialog


def tiles(dialog) -> list[str]:  # noqa: ANN001
    return [dialog.grid.item(i).text().split("\n")[0] for i in range(dialog.grid.count())]


def test_board_shows_groups_and_single_faces(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, {**THREE, 7: [9]})  # person 9 is in one photo only
    opened(qtbot, window, folder)
    dialog = board(window)
    assert sorted(tiles(dialog)) == ["Single face", "Unnamed person 1", "Unnamed person 2", "Unnamed person 3"]
    assert dialog.count.text() == "3 in the library · 1 not yet"
    dialog.grid.setCurrentRow(0)
    assert dialog.strip.count() == len(dialog.faces_of(dialog.current_key()))
    send_key(qtbot, dialog, Qt.Key.Key_S, SHIFT)  # single faces off
    assert "Single face" not in tiles(dialog)
    dialog.close()
    window._board_dialog = None  # noqa: SLF001


def test_board_merges_with_keys_keeps_the_place_and_undoes(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, {**THREE, 7: [9]})
    opened(qtbot, window, folder)
    dialog = board(window)
    before = tiles(dialog)
    single = before.index("Single face")
    into = dialog.grid.item(0).data(Qt.ItemDataRole.UserRole + 1).key
    dialog.select_key(into)
    dialog.grid.item(single).setSelected(True)
    send_key(qtbot, dialog, Qt.Key.Key_M)
    wait_saved(window)
    after = tiles(dialog)
    assert len(after) == 3 and after[0] == before[0] and "Single face" not in after
    assert "merged into" in dialog.last_report
    send_key(qtbot, dialog, Qt.Key.Key_Z, MOD)  # undo works on the board
    wait_saved(window)
    assert tiles(dialog) == before and dialog.last_report.startswith("Undone")
    dialog.close()
    window._board_dialog = None  # noqa: SLF001


def test_board_lookalikes_first_and_naming(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    dialog = board(window)
    last = dialog.grid.item(dialog.grid.count() - 1).data(Qt.ItemDataRole.UserRole + 1).key
    dialog.select_key(last)
    send_key(qtbot, dialog, Qt.Key.Key_S)
    assert dialog.current_key() == last and dialog.grid.row(dialog.grid.currentItem()) == 0
    assert all(" · " in dialog.grid.item(i).text() for i in range(1, dialog.grid.count()))  # how alike
    window._name_override = "Bea"  # noqa: SLF001
    send_key(qtbot, dialog, Qt.Key.Key_F2)
    wait_saved(window)
    assert tiles(dialog)[0] == "Bea"
    send_key(qtbot, dialog, Qt.Key.Key_O)
    assert dialog.scores == {} and sorted(tiles(dialog))[0] == "Bea"
    dialog.close()
    window._board_dialog = None  # noqa: SLF001


def test_board_opens_from_the_people_menu(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    titles = [a.text().split("\t")[0] for a in window.people_menu().actions() if a.text()]
    assert "People of this folder…" in titles
    assert window.registry.action("people.board").shortcut_label()


def test_all_named_faces_are_stored_as_examples(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    import laica.core.faces as fz

    folder = photos(tmp_path, "f", 30)
    seed(window, folder, {i: [1] for i in range(25)})
    opened(qtbot, window, folder)
    wait_saved(window)
    pid = next(iter(window.people.persons))
    assert len(window.people.store.examples()[pid]) == 25  # all kept (calibration, TEMPORARY)
    assert len(window.people.matching()[pid]) == fz.EXAMPLES_MAX  # recognition uses 20


# -- the People window: this folder / all folders, faces sorted, faces moved -------------------------


def people_window(window: MainWindow, scope: str = "folder"):  # noqa: ANN201
    from laica.ui.people_board import PeopleWindow

    dialog = PeopleWindow(window, window.people, window._name_prompt, window._menu_add, scope=scope)  # noqa: SLF001
    window._board_dialog = window._library_dialog = dialog  # noqa: SLF001
    window.registry.attach(dialog)
    dialog.show()
    QApplication.processEvents()
    return dialog


def close_window(window: MainWindow, dialog) -> None:  # noqa: ANN001
    dialog.close()
    window._board_dialog = window._library_dialog = None  # noqa: SLF001


SPLIT = {0: [1], 1: [1], 2: [1], 3: [1], 4: [2], 5: [2]}  # person 1 four times, person 2 twice


def test_window_switches_between_this_folder_and_all_folders(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, THREE)
    opened(qtbot, window, folder)
    dialog = people_window(window)
    assert dialog.shortcut_context == "S" and dialog.folders.isHidden()
    send_key(qtbot, dialog, Qt.Key.Key_V)
    assert dialog.scope == "library" and dialog.shortcut_context == "B" and not dialog.folders.isHidden()
    assert sorted(tiles(dialog)) == ["Unnamed person 1", "Unnamed person 2", "Unnamed person 3"]
    assert dialog.folders.count() == 1  # where the current person is
    assert dialog.strip.isWrapping()  # the faces wrap into rows when the divider is dragged
    send_key(qtbot, dialog, Qt.Key.Key_V)
    assert dialog.scope == "folder"
    close_window(window, dialog)


def _merged_by_mistake(qtbot, window: MainWindow, tmp_path: Path) -> tuple[Path, str]:  # noqa: ANN001
    folder = photos(tmp_path, "f", 8)
    seed(window, folder, SPLIT)
    opened(qtbot, window, folder)
    keys = [r.key for r in window.sidebar.people.rows]
    assert len(keys) == 2
    window.people.merge_many([keys[1]], keys[0])  # the mistake
    wait_saved(window)
    (pid,) = [r.key for r in window.sidebar.people.rows]
    return folder, pid


def test_faces_sorted_and_moved_back_out(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    _folder, pid = _merged_by_mistake(qtbot, window, tmp_path)
    dialog = people_window(window)
    dialog.select_key(pid)
    faces = dialog.strip.faces()
    assert len(faces) == 6
    tail = {f.item for f in faces[-2:]}  # the second person's faces gather at the end
    assert tail == {"img004", "img005"}
    for i in (4, 5):
        dialog.strip.item(i).setSelected(True)
    window._name_override = "Bob"  # noqa: SLF001
    send_key(qtbot, dialog, Qt.Key.Key_A)
    wait_saved(window)
    assert "2 faces moved to Bob" in dialog.last_report
    bob = next(p for p in window.people.persons.values() if p.name == "Bob")
    assert {f.item for f in window.people.faces_of(bob.id)} == {"img004", "img005"}
    assert len(window.people.faces_of(pid)) == 4
    ex = window.people.store.examples()
    moved = {f.vector for f in window.people.faces_of(bob.id)}
    assert not moved & {e.vector for e in ex.get(pid, [])}  # the examples went with the faces
    send_key(qtbot, dialog, Qt.Key.Key_Z, MOD)  # undoable (faces of the open folder)
    wait_saved(window)
    assert len(window.people.faces_of(pid)) == 6
    close_window(window, dialog)


def test_all_faces_window(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    _folder, pid = _merged_by_mistake(qtbot, window, tmp_path)
    dialog = people_window(window)
    dialog.select_key(pid)
    window._faces_window_no_exec = True  # noqa: SLF001
    send_key(qtbot, dialog, Qt.Key.Key_Space)
    fw = dialog.faces_window
    assert fw is not None and fw.view.count() == 6 and fw.shortcut_context == "S"
    fw.view.item(5).setSelected(True)
    window._name_override = "Carla"  # noqa: SLF001
    dialog.move_faces()  # A in the faces window moves the faces selected there
    wait_saved(window)
    assert fw.view.count() == 5 and "1 face moved to Carla" in dialog.last_report
    send_key(qtbot, fw, Qt.Key.Key_Space)  # Space again closes it instead of opening another
    assert dialog.faces_window is None and not fw.isVisible()
    close_window(window, dialog)


def test_faces_of_another_folder_are_moved_too(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    a = photos(tmp_path, "a", 4)
    seed(window, a, {0: [1], 1: [1], 2: [1]})
    b = photos(tmp_path, "b", 3, start=T0 + timedelta(days=1))
    seed(window, b, {0: [2], 1: [2]}, seed_base=0)
    opened(qtbot, window, a)
    (pid,) = [r.key for r in window.sidebar.people.rows]
    store = window.people.store
    from dataclasses import replace

    wrong = [replace(f, state=FaceState.NAMED, person_id=pid) for f in store.faces(SessionStore.key(b))]
    store.save_faces(wrong)  # person 2's faces in folder b were merged into person 1 earlier
    dialog = people_window(window, "library")
    dialog.select_key(pid)
    faces = dialog.strip.faces()
    assert len(faces) == 5 and {f.folder for f in faces[-2:]} == {SessionStore.key(b)}
    for i in (3, 4):
        dialog.strip.item(i).setSelected(True)
    window._name_override = "Dora"  # noqa: SLF001
    window._confirm_override = True  # noqa: SLF001
    dialog.move_faces()
    wait_saved(window)
    dora = store.person_by_name("Dora")
    assert dora is not None
    assert {f.folder for f in store.person_faces(dora.id)} == {SessionStore.key(b)}
    assert len(store.person_faces(pid)) == 3
    assert "Dora" in tiles(dialog)
    close_window(window, dialog)
