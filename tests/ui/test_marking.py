"""Keyboard culling (T049): P/X/U, auto-advance, multi-select, undo/redo, counts, restore banner."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.models import Mark, RestoreDecision
from laica.ui.main_window import MainWindow
from tests.helpers.files import hash_tree
from tests.ui.conftest import open_and_wait, press

MOD = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def _focus_first(window: MainWindow) -> None:
    window.gallery.list.setFocus()
    window.gallery.list.select_row(0)


def _key_at(window: MainWindow, row: int) -> str:
    key = window.proxy.key_at(row)
    assert key is not None
    return key


def test_keep_reject_clear_and_auto_advance(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    before = hash_tree(sample_folder)
    open_and_wait(qtbot, window, sample_folder)
    _focus_first(window)
    k0, k1 = _key_at(window, 0), _key_at(window, 1)
    press(qtbot, window, Qt.Key.Key_P)
    assert window.model.item(k0).mark is Mark.KEEP
    assert window.gallery.list.current_key() == k1  # auto-advanced
    press(qtbot, window, Qt.Key.Key_X)
    assert window.model.item(k1).mark is Mark.REJECT
    window.gallery.list.select_row(0)
    press(qtbot, window, Qt.Key.Key_U)
    assert window.model.item(k0).mark is Mark.NONE
    assert window.gallery.list.current_key() == k0  # clearing does not advance
    assert window.store.stored_marks(sample_folder)[k1] == (Mark.REJECT, 0)
    assert hash_tree(sample_folder) == before  # FR-016: rejecting changes no file


def test_toggle_auto_advance(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _focus_first(window)
    press(qtbot, window, Qt.Key.Key_A)
    assert window.store.get_bool("auto_advance") is False
    k0 = _key_at(window, 0)
    press(qtbot, window, Qt.Key.Key_P)
    assert window.gallery.list.current_key() == k0
    press(qtbot, window, Qt.Key.Key_A)
    assert window.store.get_bool("auto_advance") is True


def test_multi_select_reject_and_single_undo(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _focus_first(window)
    keys = [_key_at(window, r) for r in range(3)]
    press(qtbot, window, Qt.Key.Key_Right, SHIFT)
    press(qtbot, window, Qt.Key.Key_Right, SHIFT)
    assert window.gallery.list.selected_keys() == keys
    press(qtbot, window, Qt.Key.Key_X)
    assert all(window.model.item(k).mark is Mark.REJECT for k in keys)
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    assert all(window.model.item(k).mark is Mark.NONE for k in keys)
    press(qtbot, window, Qt.Key.Key_Z, MOD | SHIFT)
    assert all(window.model.item(k).mark is Mark.REJECT for k in keys)


def test_status_counts(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _focus_first(window)
    press(qtbot, window, Qt.Key.Key_P)
    press(qtbot, window, Qt.Key.Key_X)
    total = len(window.model.items)
    counts = {name: label.text() for name, label in window.sidebar.count_labels.items()}
    assert counts == {"Kept": "1", "Rejected": "1", "Unmarked": str(total - 2), "Rated": "0",
                      "Suggested to remove": "0"}
    assert window.sidebar.progress_text.text() == f"2 of {total} decided"


def test_restore_banner_flow(qtbot, window: MainWindow, sample_folder: Path, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _focus_first(window)
    k0 = _key_at(window, 0)
    press(qtbot, window, Qt.Key.Key_P)
    press(qtbot, window, Qt.Key.Key_X)
    copy = tmp_path / "copy"
    shutil.copytree(sample_folder, copy)
    open_and_wait(qtbot, window, copy)
    qtbot.waitUntil(lambda: window.restore_banner is not None, timeout=5000)
    assert window.model.item(k0).mark is Mark.NONE
    press(qtbot, window, Qt.Key.Key_R, MOD)
    assert window.restore_banner is None
    assert window.model.item(k0).mark is Mark.KEEP
    assert window.session is not None and window.session.restore_decision is RestoreDecision.RESTORED
    press(qtbot, window, Qt.Key.Key_Z, MOD)  # one undo reverts the whole restore
    assert window.model.item(k0).mark is Mark.NONE


def test_start_fresh_not_asked_again(qtbot, window: MainWindow, sample_folder: Path, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _focus_first(window)
    press(qtbot, window, Qt.Key.Key_P)
    copy = tmp_path / "copy"
    shutil.copytree(sample_folder, copy)
    open_and_wait(qtbot, window, copy)
    qtbot.waitUntil(lambda: window.restore_banner is not None, timeout=5000)
    press(qtbot, window, Qt.Key.Key_R, MOD | SHIFT)
    assert window.restore_banner is None
    open_and_wait(qtbot, window, copy)
    qtbot.wait(300)
    assert window.restore_banner is None
