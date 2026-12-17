"""The Finish overview (feature 009, T014, contracts/finish-overview.md).

Ported from the finalize overview (T062, feature 008 T004) and export overview (feature 003 T042)
tests: one overview, three parts, one confirmation.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QAbstractItemView, QApplication

from laica.core.history import mark_change
from laica.core.models import Mark
from laica.ui.finish_dialog import FinishDialog
from laica.ui.main_window import MainWindow
from tests.helpers.files import hash_tree
from tests.helpers.trash import RecordingTrash
from tests.ui.conftest import open_and_wait, press, send_key
from tests.ui.test_groups import grouped  # noqa: F401 - fixture

MOD = Qt.KeyboardModifier.ControlModifier
ALT = Qt.KeyboardModifier.AltModifier


def _mark(window: MainWindow, keys: list[str], mark: Mark) -> None:
    assert window.session is not None and window.history is not None
    window.history.apply(mark_change(window.session, keys, mark))


def _dialog(window: MainWindow, trash: RecordingTrash | None = None, target: Path | None = None,
            focus: str = "trash") -> FinishDialog:
    window.trash_factory = (lambda: trash) if trash is not None else RecordingTrash
    d = window.finish_dialog(focus=focus)
    assert isinstance(d, FinishDialog)
    if target is not None:
        d.set_target(target)
    d.show()
    QApplication.processEvents()
    return d


def _opened(qtbot, window: MainWindow, folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.grouping is not None, timeout=10000)


def _select(d: FinishDialog, key: str, name: str | None = None) -> None:
    tree = d.removal_panel.tree
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        if top.data(0, Qt.ItemDataRole.UserRole + 1) != key:
            continue
        if name is None:
            tree.setCurrentItem(top)
            return
        for j in range(top.childCount()):
            ch = top.child(j)
            if ch.data(0, Qt.ItemDataRole.UserRole + 2) == name:
                tree.setCurrentItem(ch)
                return
    raise AssertionError((key, name))


def _run(qtbot, d: FinishDialog) -> None:  # noqa: ANN001
    d.confirm_box.setChecked(True)
    assert d.finish_button.isEnabled()
    d.confirm()
    qtbot.waitUntil(lambda: d.phase == "done", timeout=10000)


# -- the Trash part (from the finalize overview) -----------------------------------------------------


def test_trash_part_lists_files_and_totals(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    _opened(qtbot, window, sample_folder)
    _mark(window, ["img_1000", "img_1001"], Mark.REJECT)
    d = _dialog(window, RecordingTrash(), sample_folder.parent / "out")
    assert d.plan is not None and d.plan.removal is not None
    names = sorted(f.name for e in d.plan.removal.entries for f in e.remove)
    assert names == ["IMG_1000.DNG", "IMG_1000.JPG", "IMG_1000.xmp",
                     "IMG_1001.DNG", "IMG_1001.DNG.xmp", "IMG_1001.JPG"]
    assert "2 photos · 6 files" in d.removal_panel.summary.text()
    assert "unmarked" in d.stay_label.text() and not d.stay_label.isHidden()
    d.reject()


def test_untick_raw_with_space_and_take_out(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    _opened(qtbot, window, sample_folder)
    _mark(window, ["img_1001", "img_1002"], Mark.REJECT)
    d = _dialog(window, RecordingTrash())
    _select(d, "img_1001", "IMG_1001.DNG")
    press(qtbot, window, Qt.Key.Key_Space)
    assert d.plan is not None and d.plan.removal is not None
    (e,) = [e for e in d.plan.removal.entries if e.item_key == "img_1001"]
    assert sorted(f.name for f in e.keep) == ["IMG_1001.DNG", "IMG_1001.DNG.xmp"]
    _select(d, "img_1002")
    press(qtbot, window, Qt.Key.Key_U)
    assert [e.item_key for e in d.plan.removal.entries] == ["img_1001"]
    assert window.model.item("img_1002").mark is Mark.NONE
    press(qtbot, window, Qt.Key.Key_Z, MOD)  # undo works inside the overview
    assert window.model.item("img_1002").mark is Mark.REJECT
    assert {e.item_key for e in d.plan.removal.entries} == {"img_1001", "img_1002"}
    d.reject()


def test_unticking_all_images_takes_item_out(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    _opened(qtbot, window, sample_folder)
    _mark(window, ["img_1003"], Mark.REJECT)
    d = _dialog(window, RecordingTrash())
    _select(d, "img_1003", "IMG_1003.DNG")
    press(qtbot, window, Qt.Key.Key_Space)
    _select(d, "img_1003", "IMG_1003.JPG")
    press(qtbot, window, Qt.Key.Key_Space)
    assert d.plan is not None and d.plan.removal is None
    assert window.model.item("img_1003").mark is Mark.NONE
    d.reject()


def test_cancel_changes_nothing_and_resets_ticks(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    before = hash_tree(sample_folder)
    _opened(qtbot, window, sample_folder)
    _mark(window, ["img_1000"], Mark.REJECT)
    trash = RecordingTrash()
    d = _dialog(window, trash)
    _select(d, "img_1000", "IMG_1000.DNG")
    press(qtbot, window, Qt.Key.Key_Space)
    press(qtbot, window, Qt.Key.Key_Escape)
    assert not d.isVisible()
    assert trash.trashed == [] and hash_tree(sample_folder) == before
    d2 = _dialog(window, trash)
    assert d2.plan is not None and d2.plan.removal is not None
    (e,) = d2.plan.removal.entries
    assert e.keep == ()  # all files ticked again
    d2.reject()


def test_confirm_needs_the_tick_and_trashes_only_ticked_files(qtbot, window: MainWindow,  # noqa: ANN001
                                                              sample_folder: Path) -> None:
    _opened(qtbot, window, sample_folder)
    _mark(window, ["img_1000", "img_1001"], Mark.REJECT)
    trash = RecordingTrash()
    d = _dialog(window, trash, sample_folder.parent / "out")
    _select(d, "img_1001", "IMG_1001.DNG")
    press(qtbot, window, Qt.Key.Key_Space)
    press(qtbot, window, Qt.Key.Key_Return, MOD)  # not ticked: nothing happens
    assert d.phase == "overview" and trash.trashed == []
    d.confirm_box.setChecked(True)
    press(qtbot, window, Qt.Key.Key_Return, MOD)
    qtbot.waitUntil(lambda: d.phase == "done", timeout=5000)
    assert sorted(p.name for p in trash.trashed) == ["IMG_1000.DNG", "IMG_1000.JPG", "IMG_1000.xmp",
                                                    "IMG_1001.JPG"]
    d.accept()


def test_permanent_delete_declined(qtbot, window: MainWindow, sample_folder: Path,  # noqa: ANN001
                                   monkeypatch: pytest.MonkeyPatch) -> None:
    _opened(qtbot, window, sample_folder)
    _mark(window, ["img_1004"], Mark.REJECT)
    trash = RecordingTrash(unavailable={"IMG_1004.JPG", "IMG_1004.DNG"})
    d = _dialog(window, trash)
    asked: list[int] = []

    def fake_ask(paths, answer, done):  # noqa: ANN001
        asked.append(len(paths))
        answer["ok"] = False
        done.set()

    monkeypatch.setattr(d, "_ask_permanent", fake_ask)
    _run(qtbot, d)
    assert asked == [2] and trash.deleted == []
    assert d.finish_result is not None and d.finish_result.removal is not None
    assert {r.value for _, r in d.finish_result.removal.failed} == {"no_trash_declined"}
    d.accept()


def test_full_flow_from_main_window(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    _opened(qtbot, window, sample_folder)
    window.gallery.list.setFocus()
    _mark(window, ["img_1005"], Mark.REJECT)
    trash = RecordingTrash()
    window.trash_factory = lambda: trash

    def drive() -> None:
        dialog = window._finish_dialog  # noqa: SLF001
        assert isinstance(dialog, FinishDialog)
        dialog.confirm_box.setChecked(True)
        dialog.confirm()
        qtbot.waitUntil(lambda: dialog.phase == "done", timeout=5000)
        dialog.accept()

    QTimer.singleShot(200, drive)
    press(qtbot, window, Qt.Key.Key_Return, MOD)  # opens the modal overview; drive() finishes
    assert sorted(p.name for p in trash.trashed) == ["IMG_1005.DNG", "IMG_1005.JPG"]
    assert window.last_finalize_result is not None


def test_nothing_rejected_runs_the_export_alone(qtbot, window: MainWindow, sample_folder: Path,  # noqa: ANN001
                                                tmp_path: Path) -> None:
    _opened(qtbot, window, sample_folder)
    _mark(window, ["img_1000"], Mark.KEEP)
    trash = RecordingTrash()
    out = tmp_path / "out"
    d = _dialog(window, trash, out)
    assert d.plan is not None and d.plan.removal is None and d.plan.export is not None
    assert "Nothing to move" in d.removal_panel.summary.text()
    _run(qtbot, d)
    assert trash.trashed == [] and any(p.name.endswith("_IMG_1000.JPG") for p in out.rglob("*"))
    d.accept()


def test_both_parts_empty_is_nothing_to_do(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    _opened(qtbot, window, sample_folder)
    d = _dialog(window, RecordingTrash())
    assert d.plan is not None and d.plan.is_empty
    assert d.confirm_box.text() == "Nothing to do" and not d.confirm_box.isEnabled()
    assert not d.finish_button.isEnabled()
    d.reject()


def test_open_suggestions_line_and_review(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    _opened(qtbot, window, sample_folder)
    d = _dialog(window, RecordingTrash())
    d.open_suggestions = 3
    d.review_suggestions()
    assert d.review_requested and not d.isVisible()


# -- the export part (from the export overview) -------------------------------------------------------


@pytest.fixture
def culled(grouped: MainWindow) -> MainWindow:  # noqa: F811
    """Burst a: two kept, one rejected; burst b: one kept; the single kept; day 2 untouched."""
    _mark(grouped, ["a_0000", "a_0002", "b_0001", "s_0000"], Mark.KEEP)
    _mark(grouped, ["a_0001"], Mark.REJECT)
    return grouped


def _rows(d: FinishDialog) -> dict[str, tuple[str, str]]:
    tree = d.export_panel.tree
    return {tree.topLevelItem(i).text(0): (tree.topLevelItem(i).text(1), tree.topLevelItem(i).text(3))
            for i in range(tree.topLevelItemCount())}


def test_mod_e_opens_finish_with_the_export_part(qtbot, culled: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    opened: list[object] = []

    def close() -> None:  # Mod+E runs the dialog modally: close it from inside its event loop
        opened.append(culled._finish_dialog)  # noqa: SLF001
        culled._finish_dialog.reject()  # noqa: SLF001

    QTimer.singleShot(50, close)
    send_key(qtbot, culled, Qt.Key.Key_E, MOD)
    assert isinstance(opened[0], FinishDialog)
    d = _dialog(culled, RecordingTrash(), tmp_path / "out", focus="export")
    rows = _rows(d)
    assert set(rows) == {"2026-06-01 09-00 Series 1", "2026-06-01 09-00 Series 2", "Singles"}
    assert rows["2026-06-01 09-00 Series 1"][0] == "2"
    assert "8 photos unmarked stay" in d.stay_label.text()
    assert d.show_unmarked_button.isVisible()
    assert not d.finish_button.isEnabled()
    d.confirm_box.setChecked(True)
    assert d.finish_button.isEnabled()
    assert "4 photos" in d.confirm_box.text() and "1 photo" in d.confirm_box.text()
    d.reject()


def test_show_unmarked_closes_and_filters(qtbot, culled: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    def drive() -> None:
        send_key(qtbot, culled._finish_dialog, Qt.Key.Key_U, MOD)  # noqa: SLF001

    QTimer.singleShot(100, drive)
    culled.trash_factory = RecordingTrash
    culled.open_export()
    assert culled.proxy.mark_filter is Mark.NONE
    assert culled.proxy.rowCount() == 8


def test_f2_renames_a_folder_and_the_group(qtbot, culled: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    d = _dialog(culled, RecordingTrash(), tmp_path / "out", focus="export")
    tree = d.export_panel.tree
    item = next(tree.topLevelItem(i) for i in range(tree.topLevelItemCount())
                if tree.topLevelItem(i).text(0).endswith("Series 1"))
    tree.setCurrentItem(item)
    tree.setFocus()
    send_key(qtbot, d, Qt.Key.Key_F2)
    assert tree.state() == QAbstractItemView.State.EditingState
    send_key(qtbot, d, Qt.Key.Key_Escape)  # the editor takes Esc (cancels the edit), not the dialog
    assert d.isVisible() and tree.state() != QAbstractItemView.State.EditingState
    item.setText(0, "Heron take-off")  # as if typed and confirmed with Enter
    qtbot.waitUntil(lambda: "Heron take-off" in _rows(d), timeout=2000)
    assert culled.grouping.group_of("a_0000").name == "Heron take-off"
    assert culled.history.can_undo  # the rename is an ordinary, undoable grouping change
    d.reject()


def test_confirmed_finish_exports_trashes_and_records(qtbot, culled: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    source = culled.session.folder_path
    before = hash_tree(source)
    out = tmp_path / "out"
    trash = RecordingTrash()
    d = _dialog(culled, trash, out)
    _run(qtbot, d)
    after = hash_tree(out)
    by_original = {Path(k).name.split("_", 2)[2]: v for k, v in after.items()}
    assert by_original["a_0000.JPG"] == before["a_0000.JPG"]
    assert by_original["b_0001.DNG"] == before["b_0001.DNG"]  # RAW of the pair too
    assert all(Path(k).name[:11].count("-") == 2 for k in after)  # <date>_<number>_ prefix
    assert len(after) == 5
    assert [p.name for p in trash.trashed] == ["a_0001.JPG"]
    assert "cannot move" in d.summary_label.text().lower()
    assert d.reveal_button.isVisible()
    d.accept()
    moved = {"a_0000", "a_0002", "b_0001", "s_0000"}
    qtbot.waitUntil(lambda: not moved & set(culled.model.keys()), timeout=10000)
    assert {row[0] for row in culled.store.export_log(source)} == moved
    assert culled.store.get_setting("export.last_target_parent") == str(tmp_path)


def test_switches_and_prefix(qtbot, culled: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    d = _dialog(culled, RecordingTrash(), tmp_path / "out")
    assert d.plan is not None and d.plan.export is not None and d.plan.removal is not None
    press(qtbot, culled, Qt.Key.Key_T, ALT)
    assert d.plan.removal is None and not d.trash_switch.isChecked()
    assert culled.store.get_bool("finish.trash_on") is False
    press(qtbot, culled, Qt.Key.Key_E, ALT)
    assert d.plan.is_empty and not d.confirm_box.isEnabled()
    press(qtbot, culled, Qt.Key.Key_E, ALT)
    names = [n for _f, e in d.plan.export.entries for n in e.target_names]
    assert all(n.startswith("2026-") for n in names)
    press(qtbot, culled, Qt.Key.Key_N, ALT)
    assert not d.export_panel.prefix and culled.store.get_bool("finish.prefix") is False
    names = [n for _f, e in d.plan.export.entries for n in e.target_names]
    assert "a_0000.JPG" in names
    d.reject()


def test_target_inside_source_is_refused(culled: MainWindow) -> None:
    d = _dialog(culled, RecordingTrash(), culled.session.folder_path / "export")
    d.confirm_box.setChecked(True)
    assert not d.finish_button.isEnabled()
    assert "inside" in d.export_panel.problem_label.text()
    d.reject()


def test_default_target(culled: MainWindow) -> None:
    d = culled.finish_dialog()
    assert d is not None
    src = culled.session.folder_path
    assert d.target == src.parent / f"{src.name} — export"
    d.reject()


def test_custom_keys_of_the_old_export_window_are_dropped_with_a_note(qtbot, tmp_path: Path) -> None:  # noqa: ANN001
    """Feature 009: context E is gone; its stored custom keys are dropped once, with a note."""
    import json

    from laica.core.session_store import SessionStore
    from laica.ui.shortcuts import ActionRegistry

    store = SessionStore(tmp_path / "keys.sqlite3")
    store.set_setting("keys.custom", json.dumps({"export.move": ["Mod+M"], "cull.keep": ["K"]}))
    w = MainWindow(store, ActionRegistry())
    qtbot.addWidget(w)
    w.show()
    qtbot.waitUntil(lambda: "old Export window" in w.statusBar().currentMessage(), timeout=2000)
    assert [c.key for c in w.registry.action("cull.keep").chords] == ["K"]  # other custom keys stay
    w.shutdown()
    store.close()


def test_a_tree_finishes_flat_and_trashes_in_place(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    """Feature 012 (US4): the overview names each file's folder; kept photos export flat."""
    from tests.helpers.trees import quickstart_tree

    root = quickstart_tree(tmp_path / "tree")
    _opened(qtbot, window, root)
    _mark(window, ["card10/detail/img_0001"], Mark.REJECT)
    _mark(window, ["card2/img_0001", "card10/img_0001", "img_0001"], Mark.KEEP)
    trash = RecordingTrash()
    out = tmp_path / "out"
    d = _dialog(window, trash, out)
    tree = d.removal_panel.tree
    assert tree.topLevelItem(0).text(0).endswith("in Card10 › Detail")
    assert tree.topLevelItem(0).child(0).text(0) == "Card10/Detail/IMG_0001.JPG"
    _run(qtbot, d)
    assert [p.relative_to(root.resolve()).as_posix() for p in trash.trashed] == ["Card10/Detail/IMG_0001.JPG"]
    exported = sorted(p.relative_to(out).as_posix() for p in out.rglob("*.JPG"))
    assert len(exported) == 3
    assert all(p.count("/") == 1 for p in exported)  # flat: <group or Singles>/<file>
    assert not (out / "Card2").exists() and not (out / "Card10").exists()
