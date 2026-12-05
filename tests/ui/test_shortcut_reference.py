"""Searchable shortcut reference (US1, FR-002–FR-005, research H1; T009)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.models import Mark
from laica.ui.main_window import MainWindow
from laica.ui.shortcut_reference import ShortcutReference
from laica.ui.shortcuts import CONTEXT_TITLES, G, L
from tests.ui.conftest import open_and_wait, press, send_key


def _open(qtbot, window: MainWindow) -> ShortcutReference:  # noqa: ANN001
    window.registry.trigger("help.reference")
    ref = window.shortcut_reference
    qtbot.waitUntil(ref.isVisible)
    return ref


def _type(qtbot, ref: ShortcutReference, text: str) -> None:  # noqa: ANN001
    ref.search.clear()
    qtbot.keyClicks(ref.search, text)
    QApplication.processEvents()


def test_lists_every_action_with_keys(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    ref = _open(qtbot, window)
    titles = {row.title for row in ref.visible_rows()}
    for action in window.registry.actions():
        if action.chords and (action.contexts or action.id in window.registry.global_actions):
            assert action.title in titles, action.id


def test_active_context_first(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    ref = _open(qtbot, window)
    assert ref.group_order()[0] == CONTEXT_TITLES[G]
    ref.hide()
    window.open_loupe()
    ref = _open(qtbot, window)
    assert ref.group_order()[0] == CONTEXT_TITLES[L]


def test_search_by_name(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    ref = _open(qtbot, window)
    _type(qtbot, ref, "rej")
    rows = ref.visible_rows()
    assert rows and all("rej" in (r.title + r.group).lower() for r in rows)
    assert any(r.title.startswith("Reject") for r in rows)


def test_single_character_matches_keys_only(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    ref = _open(qtbot, window)
    _type(qtbot, ref, "z")
    ids = {r.action_id for r in ref.visible_rows()}
    assert ids == {"zoom.toggle", "compare.zoom_toggle"}  # Z in the large view and the comparison
    _type(qtbot, ref, "mod+z")
    assert "edit.undo" in {r.action_id for r in ref.visible_rows()}


def test_no_match(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    ref = _open(qtbot, window)
    _type(qtbot, ref, "qwertyuiop")
    assert ref.visible_rows() == []
    assert ref.no_match.isVisible()


def test_escape_closes_and_typing_marks_nothing(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    ref = _open(qtbot, window)
    ref.activateWindow()
    ref.search.setFocus()
    send_key(qtbot, ref, Qt.Key.Key_P, text="p")
    assert ref.search.text() == "p"
    it = window.current_item()
    assert it is not None and it.mark is Mark.NONE
    send_key(qtbot, ref, Qt.Key.Key_Escape)  # first Escape clears the search
    assert ref.search.text() == "" and ref.isVisible()
    send_key(qtbot, ref, Qt.Key.Key_Escape)
    assert not ref.isVisible()


def test_stays_open_while_culling(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.store.set_setting("auto_advance", "false")
    ref = _open(qtbot, window)
    window.activateWindow()
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_P)
    it = window.current_item()
    assert it is not None and it.mark is Mark.KEEP
    assert ref.isVisible()


def test_a_dialog_of_another_window_does_not_set_the_context(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    """Feature 008 (T003): a modal dialog left open by another window (e.g. an earlier test) must not
    decide this window's active context."""
    from PySide6.QtWidgets import QDialog, QWidget

    other = QWidget()
    qtbot.addWidget(other)
    foreign = QDialog(other)
    foreign.shortcut_context = "F"  # type: ignore[attr-defined]
    foreign.setModal(True)
    foreign.show()
    qtbot.waitUntil(lambda: QApplication.activeModalWidget() is foreign)
    assert window.active_contexts() == [G]
    own = QDialog(window)
    own.shortcut_context = "F"  # type: ignore[attr-defined]
    own.setModal(True)
    own.show()
    qtbot.waitUntil(lambda: QApplication.activeModalWidget() is own)
    assert window.active_contexts() == ["F"]
    own.close()
    foreign.close()
