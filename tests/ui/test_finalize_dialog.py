"""Finalize overview (T062): ticks, take-out, cancel, confirm, permanent-delete decline."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from laica.core.models import Mark
from laica.ui.finalize_dialog import FinalizeDialog
from laica.ui.main_window import MainWindow
from tests.helpers.files import hash_tree
from tests.helpers.trash import RecordingTrash
from tests.ui.conftest import open_and_wait, press

MOD = Qt.KeyboardModifier.ControlModifier


def _reject(window: MainWindow, keys: list[str]) -> None:
    from laica.core.history import mark_change

    assert window.session is not None and window.history is not None
    window.history.apply(mark_change(window.session, keys, Mark.REJECT))


def _dialog(window: MainWindow, trash: RecordingTrash) -> FinalizeDialog:
    assert window.session is not None and window.history is not None
    d = FinalizeDialog(window, window.session, window.history, lambda: trash,
                       lambda k: window.model.thumbs.get(k), window.bridge)
    d.suppress_result_dialog = True
    window._finalize_dialog = d
    window.registry.attach(d)  # as MainWindow.open_finalize does
    d.show()
    QApplication.processEvents()
    return d


def _select(d: FinalizeDialog, key: str, name: str | None = None) -> None:
    for i in range(d.tree.topLevelItemCount()):
        top = d.tree.topLevelItem(i)
        if top.data(0, Qt.ItemDataRole.UserRole + 1) != key:
            continue
        if name is None:
            d.tree.setCurrentItem(top)
            return
        for j in range(top.childCount()):
            ch = top.child(j)
            if ch.data(0, Qt.ItemDataRole.UserRole + 2) == name:
                d.tree.setCurrentItem(ch)
                return
    raise AssertionError((key, name))


def test_overview_lists_files_and_totals(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _reject(window, ["img_1000", "img_1001"])
    d = _dialog(window, RecordingTrash())
    names = sorted(f.name for e in d.plan.entries for f in e.remove)
    assert names == ["IMG_1000.DNG", "IMG_1000.JPG", "IMG_1000.xmp",
                     "IMG_1001.DNG", "IMG_1001.DNG.xmp", "IMG_1001.JPG"]
    assert "2 photos · 6 files" in d.summary.text()
    assert "unmarked photo" in d.unmarked.text()
    d.reject()


def test_untick_raw_with_space_and_take_out(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _reject(window, ["img_1001", "img_1002"])
    d = _dialog(window, RecordingTrash())
    _select(d, "img_1001", "IMG_1001.DNG")
    press(qtbot, window, Qt.Key.Key_Space)
    (e,) = [e for e in d.plan.entries if e.item_key == "img_1001"]
    assert sorted(f.name for f in e.keep) == ["IMG_1001.DNG", "IMG_1001.DNG.xmp"]
    _select(d, "img_1002")
    press(qtbot, window, Qt.Key.Key_U)
    assert [e.item_key for e in d.plan.entries] == ["img_1001"]
    assert window.model.item("img_1002").mark is Mark.NONE
    press(qtbot, window, Qt.Key.Key_Z, MOD)  # undo works inside the overview
    assert window.model.item("img_1002").mark is Mark.REJECT
    assert {e.item_key for e in d.plan.entries} == {"img_1001", "img_1002"}
    d.reject()


def test_unticking_all_images_takes_item_out(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _reject(window, ["img_1003"])
    d = _dialog(window, RecordingTrash())
    _select(d, "img_1003", "IMG_1003.DNG")
    press(qtbot, window, Qt.Key.Key_Space)
    _select(d, "img_1003", "IMG_1003.JPG")
    press(qtbot, window, Qt.Key.Key_Space)
    assert d.plan.entries == ()
    assert window.model.item("img_1003").mark is Mark.NONE
    d.reject()


def test_cancel_changes_nothing_and_resets_ticks(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    before = hash_tree(sample_folder)
    open_and_wait(qtbot, window, sample_folder)
    _reject(window, ["img_1000"])
    trash = RecordingTrash()
    d = _dialog(window, trash)
    _select(d, "img_1000", "IMG_1000.DNG")
    press(qtbot, window, Qt.Key.Key_Space)
    press(qtbot, window, Qt.Key.Key_Escape)
    assert not d.isVisible()
    assert trash.trashed == [] and hash_tree(sample_folder) == before
    d2 = _dialog(window, trash)
    (e,) = d2.plan.entries
    assert e.keep == ()  # all files ticked again
    d2.reject()


def test_confirm_trashes_only_ticked_files(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _reject(window, ["img_1000", "img_1001"])
    trash = RecordingTrash()
    d = _dialog(window, trash)
    _select(d, "img_1001", "IMG_1001.DNG")
    press(qtbot, window, Qt.Key.Key_Space)
    press(qtbot, window, Qt.Key.Key_Return, MOD)
    qtbot.waitUntil(lambda: d.removal_result is not None, timeout=5000)
    assert sorted(p.name for p in trash.trashed) == ["IMG_1000.DNG", "IMG_1000.JPG", "IMG_1000.xmp",
                                                    "IMG_1001.JPG"]


def test_permanent_delete_declined(qtbot, window: MainWindow, sample_folder: Path, monkeypatch) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _reject(window, ["img_1004"])
    trash = RecordingTrash(unavailable={"IMG_1004.JPG", "IMG_1004.DNG"})
    d = _dialog(window, trash)
    asked: list[int] = []

    def fake_ask(paths, answer, done):  # noqa: ANN001
        asked.append(len(paths))
        answer["ok"] = False
        done.set()

    monkeypatch.setattr(d, "_ask_permanent", fake_ask)
    d.confirm()
    qtbot.waitUntil(lambda: d.removal_result is not None, timeout=5000)
    assert asked == [2]
    assert trash.deleted == []
    assert {r.value for _, r in d.removal_result.failed} == {"no_trash_declined"}


def test_full_flow_from_main_window(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.gallery.list.setFocus()
    _reject(window, ["img_1005"])
    trash = RecordingTrash()
    window.trash_factory = lambda: trash
    window.show_finalize_results = False

    def drive() -> None:
        dialog = window._finalize_dialog
        assert dialog is not None
        dialog.confirm()

    QTimer.singleShot(200, drive)
    press(qtbot, window, Qt.Key.Key_Return, MOD)  # opens the modal overview; drive() confirms
    assert sorted(p.name for p in trash.trashed) == ["IMG_1005.DNG", "IMG_1005.JPG"]


# -- feature 008 (T004): finishing when nothing is rejected -------------------------------------


def test_nothing_rejected_offers_finish_culling(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    before = hash_tree(sample_folder)
    trash = RecordingTrash()
    d = _dialog(window, trash)
    assert "Nothing will be removed" in d.summary.text()
    assert d.confirm_button.isEnabled() and d.confirm_button.text().startswith("Finish culling")
    assert d.confirm_button.objectName() != "danger"
    press(qtbot, d, Qt.Key.Key_Return, MOD)
    qtbot.waitUntil(lambda: not d.isVisible())
    assert d.finished_without_removal and d.removal_result is None
    assert trash.trashed == [] and trash.deleted == []
    assert hash_tree(sample_folder) == before


def test_rejected_photos_keep_the_trash_flow(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _reject(window, ["img_1000"])
    d = _dialog(window, RecordingTrash())
    assert d.confirm_button.text().startswith("Move to Trash") and d.confirm_button.objectName() == "danger"
    assert not d.finished_without_removal
    d.reject()


def test_open_suggestions_line_stays_when_finishing(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    assert window.session is not None and window.history is not None
    d = FinalizeDialog(window, window.session, window.history, RecordingTrash,
                       lambda k: window.model.thumbs.get(k), window.bridge, open_suggestions=3)
    d.show()
    QApplication.processEvents()
    assert d.confirm_button.text().startswith("Finish culling")
    texts = " ".join(lbl.text() for lbl in d.findChildren(type(d.summary)))
    assert "3 suggestions" in texts
    d.reject()
