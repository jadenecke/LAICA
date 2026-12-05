"""Finishing the culling (feature 008, T006): with nothing rejected, Finalize finishes without
touching a file and offers to export the kept photos."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QTimer

from laica.ui.main_window import MainWindow
from tests.helpers.files import hash_tree
from tests.helpers.trash import RecordingTrash
from tests.ui.conftest import open_and_wait, press

MOD = Qt.KeyboardModifier.ControlModifier


def _finish(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    def drive() -> None:
        dialog = window._finalize_dialog  # noqa: SLF001
        assert dialog is not None and dialog.confirm_button.text().startswith("Finish culling")
        dialog.confirm()

    QTimer.singleShot(200, drive)
    press(qtbot, window, Qt.Key.Key_Return, MOD)  # opens the modal overview; drive() finishes


@pytest.mark.parametrize("answer", [True, False])
def test_finish_with_nothing_rejected_offers_export(qtbot, window: MainWindow, sample_folder: Path,  # noqa: ANN001
                                                    monkeypatch: pytest.MonkeyPatch, answer: bool) -> None:
    open_and_wait(qtbot, window, sample_folder)
    window.gallery.list.setFocus()
    before = hash_tree(sample_folder)
    trash = RecordingTrash()
    window.trash_factory = lambda: trash
    applied: list[object] = []
    monkeypatch.setattr(window.store, "apply_finalize_result", lambda *a: applied.append(a))
    exported: list[bool] = []
    monkeypatch.setattr(window, "open_export", lambda: exported.append(True))
    asked: list[str] = []

    def offer(text: str) -> bool:
        asked.append(text)
        return answer

    window._export_offer_override = offer  # noqa: SLF001
    _finish(qtbot, window)
    assert asked == ["Export the kept photos now?"]
    assert exported == ([True] if answer else [])
    assert applied == [] and trash.trashed == [] and trash.deleted == []
    assert hash_tree(sample_folder) == before
    assert "Culling finished — nothing removed" in window.statusBar().currentMessage()
