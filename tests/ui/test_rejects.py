"""Suggested rejects in the window (feature 006): T014, T023, T028, T039, T042.

Measurements of synthetic photos (tests/helpers/quality_images.py) are stored in the catalog
before a folder is opened, with the photos' real signatures; everything after measuring runs as
in the app.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core import quality as Q
from laica.core.models import Group, GroupOrigin, Mark
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from laica.ui.main_window import LOUPE_PAGE, MainWindow
from tests.helpers import quality_images as q
from tests.helpers.makernotes import fuji, fuji_series
from tests.ui.conftest import open_and_wait, press

SHIFT = Qt.KeyboardModifier.ShiftModifier
MOD = Qt.KeyboardModifier.ControlModifier
ALT = Qt.KeyboardModifier.AltModifier
T0 = datetime(2026, 12, 1, 14, 0, 0)

_SHARP = q.sharp_texture()
MEASURES = {
    "sharp": Q.pack(Q.measure(_SHARP)),
    "black": Q.pack(Q.measure(q.black())),
    "blurred": Q.pack(Q.measure(q.blurred(_SHARP, 8))),
    "soft": Q.pack(Q.measure(q.blurred(_SHARP, 1))),  # a weaker frame (≈ half as sharp), not a failure
}


def photos(tmp_path: Path, n: int, step: timedelta = timedelta(minutes=1)) -> Path:
    return fuji_series(tmp_path / "f", [(f"IMG{i:03d}", T0 + i * step, fuji(), None) for i in range(n)])


def seed(window: MainWindow, folder: Path, kinds: dict[int, str], groups: list[list[int]] = (),  # type: ignore[assignment]
         level: str = "cautious") -> list[str]:
    """Store measurements (photo index → MEASURES key, "sharp" by default) and user groups;
    returns the item keys in name order."""
    store = window.store
    store.set_setting("rejects.level", level)
    items = sorted(scan_folder(folder), key=lambda it: it.base_key)
    store.open(folder, items)
    keys = [it.base_key for it in items]
    store.save_qualities(folder, [(it.base_key, it.signature, Q.QUALITY_VERSION, MEASURES[kinds.get(i, "sharp")])
                                  for i, it in enumerate(items)])
    if groups:
        fkey = SessionStore.key(folder)
        store.save_groups(folder, [Group(f"g{n}", fkey, f"Group {n}", GroupOrigin.USER,
                                         tuple(keys[i] for i in members), None)
                                   for n, members in enumerate(groups)])
    return keys


def opened(qtbot, window: MainWindow, folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, folder)
    QApplication.processEvents()


def wait_saved(window: MainWindow) -> None:
    window._persist_queue.submit(lambda: None).result()  # noqa: SLF001
    QApplication.processEvents()


def mark(window: MainWindow, key: str) -> Mark:
    it = window.model.item(key)
    assert it is not None
    return it.mark


def select(qtbot, window: MainWindow, key: str) -> None:  # noqa: ANN001
    window.gallery.list.select_row(window.proxy.row_of(key))
    QApplication.processEvents()


# -- US1: the section, reject all (T014) ----------------------------------------------------------


def test_section_after_the_groups_reject_all_and_undo(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 6)
    keys = seed(window, folder, {1: "blurred", 3: "black"})
    opened(qtbot, window, folder)
    assert set(window.rejects.entries) == {keys[1], keys[3]}
    assert window.model.keys()[-2:] == [keys[3], keys[1]]  # after everything, black frames first
    info = window.model.group_info(keys[3])
    assert info is not None and info.group_id == "rejects:BLACK" and "Black frame" in info.name
    assert all(mark(window, k) is Mark.NONE for k in keys)  # nothing decided (Principle II)
    assert window.status.count_labels["Suggested to remove"].text() == "2"

    press(qtbot, window, Qt.Key.Key_B, MOD | SHIFT)
    wait_saved(window)
    assert mark(window, keys[1]) is Mark.REJECT and mark(window, keys[3]) is Mark.REJECT
    assert window.model.in_section(keys[1]) and window.rejects.entries[keys[1]].confirmed  # stays (FR-011)
    assert window.status.count_labels["Suggested to remove"].text() == "0"

    press(qtbot, window, Qt.Key.Key_Z, MOD)  # one step undoes it all
    wait_saved(window)
    assert mark(window, keys[1]) is Mark.NONE and not window.rejects.entries[keys[1]].confirmed
    assert window.store.suggestion_states(folder) == {}


def test_x_confirms_one_and_hand_rejects_stay_in_their_group(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 5)
    keys = seed(window, folder, {1: "blurred", 2: "black"})
    opened(qtbot, window, folder)
    select(qtbot, window, keys[2])
    press(qtbot, window, Qt.Key.Key_X)
    wait_saved(window)
    assert window.rejects.entries[keys[2]].confirmed and not window.rejects.entries[keys[1]].confirmed
    select(qtbot, window, keys[4])  # a sharp photo, rejected by hand (FR-011a)
    press(qtbot, window, Qt.Key.Key_X)
    assert mark(window, keys[4]) is Mark.REJECT and not window.model.in_section(keys[4])


def test_filter_and_jump(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 5)
    keys = seed(window, folder, {0: "blurred", 2: "black"})
    opened(qtbot, window, folder)
    select(qtbot, window, keys[4])
    press(qtbot, window, Qt.Key.Key_R, SHIFT)  # go to the section
    assert window.gallery.list.current_key() == keys[2]
    press(qtbot, window, Qt.Key.Key_B)  # next suggestion
    assert window.gallery.list.current_key() == keys[0]
    press(qtbot, window, Qt.Key.Key_B, ALT)  # filter: only the section
    assert window.proxy.visible_keys() == [keys[2], keys[0]]
    assert window.status.filter_chips["Suggested"].isChecked()


def test_finalize_leaves_open_suggestions_alone(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 4)
    keys = seed(window, folder, {1: "blurred", 2: "black"})
    opened(qtbot, window, folder)
    select(qtbot, window, keys[2])
    press(qtbot, window, Qt.Key.Key_X)
    assert window.session is not None and window.history is not None
    qtbot.waitUntil(lambda: window.grouping is not None, timeout=10000)
    dialog = window.finish_dialog()  # feature 009: the Finish overview's Trash part
    assert dialog is not None and dialog.plan.removal is not None
    assert {e.item_key for e in dialog.plan.removal.entries} == {keys[2]}  # only the rejected one
    assert dialog.open_suggestions == 1
    assert not dialog.suggestions.isHidden() and "1 suggestion" in dialog.suggestions.text()
    dialog.review_suggestions()
    assert dialog.review_requested
    dialog.close()


# -- US2: taking photos back (T023) ----------------------------------------------------------------


def test_taken_back_photos_return_to_their_group(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 6)
    keys = seed(window, folder, {1: "black", 4: "blurred"}, groups=[[0, 1, 2]])
    opened(qtbot, window, folder)
    assert window.model.in_section(keys[1]) and window.model.in_section(keys[4])
    select(qtbot, window, keys[1])
    press(qtbot, window, Qt.Key.Key_P)  # keep: back into "Group 0", between its neighbours
    wait_saved(window)
    assert mark(window, keys[1]) is Mark.KEEP and not window.model.in_section(keys[1])
    info = window.model.group_info(keys[1])
    assert info is not None and info.group_id == "g0"
    order = window.model.keys()
    assert order.index(keys[0]) < order.index(keys[1]) < order.index(keys[2])
    assert window.gallery.list.current_key() == keys[4]  # carries on with the section (T026)
    press(qtbot, window, Qt.Key.Key_D)  # not a reject: a single stays a single
    wait_saved(window)
    assert mark(window, keys[4]) is Mark.NONE and not window.model.in_section(keys[4])
    info4 = window.model.group_info(keys[4])
    assert info4 is None or not info4.group_id.startswith("rejects:")
    press(qtbot, window, Qt.Key.Key_Z, MOD)  # undo puts it back into the section
    wait_saved(window)
    assert window.model.in_section(keys[4])
    press(qtbot, window, Qt.Key.Key_Z, SHIFT | MOD)
    wait_saved(window)
    opened(qtbot, window, folder)  # re-opened: not suggested again
    assert not window.model.in_section(keys[1]) and not window.model.in_section(keys[4])


def test_taken_back_after_a_group_merge(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 6)
    keys = seed(window, folder, {1: "black"}, groups=[[0, 1], [2, 3]])
    opened(qtbot, window, folder)
    select(qtbot, window, keys[2])
    window.merge_group(-1)  # "Group 1" into "Group 0" while the photo is in the section
    select(qtbot, window, keys[1])
    press(qtbot, window, Qt.Key.Key_U)  # unmark = take back
    gid = window.model.group_info(keys[1]).group_id  # type: ignore[union-attr]
    assert gid == window.model.group_info(keys[3]).group_id  # type: ignore[union-attr]
    assert not gid.startswith("rejects:")


def test_changed_file_is_suggested_again(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 3)
    keys = seed(window, folder, {1: "black"})
    opened(qtbot, window, folder)
    select(qtbot, window, keys[1])
    press(qtbot, window, Qt.Key.Key_D)
    wait_saved(window)
    st = window.store.suggestion_states(folder)[keys[1]]
    assert st.reasons == ("BLACK",)
    window.rejects.states[keys[1]] = type(st)(st.state, st.reasons, "an older file")
    window.rejects.recompute()
    assert window.model.in_section(keys[1])


# -- US3: why (T028) --------------------------------------------------------------------------------


def test_large_view_shows_the_reason_and_details(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 3)
    keys = seed(window, folder, {1: "blurred"})
    opened(qtbot, window, folder)
    select(qtbot, window, keys[1])
    window.open_loupe()
    assert window.stack.currentIndex() == LOUPE_PAGE
    assert window._loupe_suggestion(keys[1]) == (("Blurred",), False)  # noqa: SLF001
    press(qtbot, window, Qt.Key.Key_D, SHIFT)
    assert window.loupe.show_details
    texts, faces, sharpest = window._suggestion_details(keys[1])  # noqa: SLF001
    assert texts and texts[0].startswith("Blurred: Nothing is in focus") and faces == [] and sharpest is not None
    window.loupe.repaint()  # paints without errors


# -- US4: level and switches (T039) -----------------------------------------------------------------


def test_level_switches_and_off(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 4)
    keys = seed(window, folder, {1: "blurred", 2: "black"})
    opened(qtbot, window, folder)
    window.store.set_setting("rejects.off", "BLACK,COPY")
    window.suggestion_settings_changed()
    assert set(window.rejects.entries) == {keys[1]}
    window.store.set_setting("rejects.off", "COPY")
    window.store.set_setting("rejects.level", "off")
    window.suggestion_settings_changed()
    assert window.rejects.entries == {} and not window.model.section
    window.rejects.measures.clear()
    window.rejects.start()
    assert not window.rejects.busy  # no analysis when off


# -- US5: weaker near-duplicates per group (T042) ---------------------------------------------------


def test_weaker_duplicates_in_one_group(qtbot, window: MainWindow, tmp_path: Path,  # noqa: ANN001
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    folder = photos(tmp_path, 6, step=timedelta(seconds=1))
    keys = seed(window, folder, {1: "soft", 4: "soft"}, groups=[[0, 1, 2], [3, 4, 5]])
    monkeypatch.setattr("laica.ui.rejects.similarity", lambda _a, _b: 0.99)
    opened(qtbot, window, folder)
    for k in keys:
        window.descriptors.setdefault(k, object())  # type: ignore[arg-type]
    assert window.rejects.dup_of == {}
    select(qtbot, window, keys[0])
    press(qtbot, window, Qt.Key.Key_D, MOD | SHIFT)  # switch on for "Group 0" only
    assert set(window.rejects.dup_of) == {keys[1]}  # not in "Group 1"
    assert not window.model.in_section(keys[1])  # stays in its group, with a tab
    assert window._suggestion_info(keys[1]).weaker_than  # type: ignore[union-attr]  # noqa: SLF001
    press(qtbot, window, Qt.Key.Key_X, ALT | SHIFT)
    wait_saved(window)
    assert mark(window, keys[1]) is Mark.REJECT and window.model.group_info(keys[1]).group_id == "g0"  # type: ignore[union-attr]
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    select(qtbot, window, keys[1])
    press(qtbot, window, Qt.Key.Key_D)  # not a reject: the tab goes for good
    assert keys[1] not in window.rejects.dup_of
    assert window.store.dup_check_groups(folder) == {"g0"}


def test_duplicate_switch_follows_group_edits(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = photos(tmp_path, 4)
    seed(window, folder, {}, groups=[[0, 1], [2, 3]])
    opened(qtbot, window, folder)
    window.rejects.set_dup_group("g0", True)
    old = list(window.grouping.groups)  # type: ignore[union-attr]
    merged = Group("g9", old[0].folder, "M", GroupOrigin.USER, old[0].members + old[1].members, None)
    window.rejects.groups_changed(old, [merged])
    assert "g9" in window.rejects.dup_groups


def test_group_switch_covers_the_whole_group(qtbot, window: MainWindow, tmp_path: Path,  # noqa: ANN001
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    """Feature 009: switched on for a group, every clearly softer photo of it is marked, not
    only frames of a burst seconds apart."""
    folder = photos(tmp_path, 3)  # a minute apart
    keys = seed(window, folder, {1: "soft"}, groups=[[0, 1, 2]])
    monkeypatch.setattr("laica.ui.rejects.similarity", lambda _a, _b: 0.2)  # not alike either
    opened(qtbot, window, folder)
    for k in keys:
        window.descriptors.setdefault(k, object())  # type: ignore[arg-type]
    window.rejects.duplicates_everywhere = True  # the setting for all groups keeps the burst rule
    window.rejects.recompute()
    assert window.rejects.dup_of == {}
    window.rejects.duplicates_everywhere = False
    select(qtbot, window, keys[0])
    press(qtbot, window, Qt.Key.Key_D, MOD | SHIFT)
    assert set(window.rejects.dup_of) == {keys[1]}
