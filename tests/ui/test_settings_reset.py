"""Custom shortcuts, clearing a folder's progress, resetting settings (follow-up of feature 003)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.models import Mark
from laica.ui.main_window import MainWindow
from laica.ui.shortcuts import ActionRegistry, chord
from tests.ui.conftest import open_and_wait, press


class FakeCapture:
    """Stands in for the key-capture dialog: "presses" a fixed shortcut."""

    def __init__(self, spec: str) -> None:
        self.spec = spec

    def __call__(self, _title: str, _parent: object) -> FakeCapture:
        self.chord = chord(self.spec)
        return self

    def exec(self) -> bool:
        return True


def _menu_text(window: MainWindow, aid: str) -> str:
    return next(qa.text() for a, qa in window._menu_actions if a == aid)


def test_change_a_shortcut_and_keep_it(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.store.set_setting("auto_advance", "false")
    ref = window.shortcut_reference
    ref.open()
    ref.select_action("cull.keep")
    ref.capture_factory = FakeCapture("K")
    ref.change_selected()
    assert "K" in _menu_text(window, "cull.keep")
    ref.close()
    key = window.gallery.list.current_key()
    press(qtbot, window, Qt.Key.Key_P)  # the old key does nothing now
    assert window.model.item(key).mark is Mark.NONE
    press(qtbot, window, Qt.Key.Key_K)
    assert window.model.item(key).mark is Mark.KEEP
    # A new window (next start) restores the custom key.
    w2 = MainWindow(window.store, ActionRegistry())
    qtbot.addWidget(w2)
    assert w2.registry.binding("G", chord("K")).id == "cull.keep"
    w2.shutdown()


def test_taking_over_a_used_key_asks(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    ref = window.shortcut_reference
    ref.open()
    ref.select_action("cull.keep")
    ref.capture_factory = FakeCapture("X")
    answers = [False, True]
    ref.confirm_take_over = lambda *_a: answers.pop(0)  # type: ignore[method-assign]
    ref.change_selected()
    assert window.registry.binding("G", chord("X")).id == "cull.reject"  # declined
    ref.change_selected()
    assert window.registry.binding("G", chord("X")).id == "cull.keep"
    assert window.registry.action("cull.reject").chords == []
    window.registry.reset_all()
    assert window.registry.binding("G", chord("X")).id == "cull.reject"
    ref.close()


def test_clear_folder_progress(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    qtbot.waitUntil(lambda: window.grouping_settled, timeout=20000)
    window.store.set_setting("auto_advance", "false")
    press(qtbot, window, Qt.Key.Key_P)
    press(qtbot, window, Qt.Key.Key_3)
    thumbs = Path(window.thumb_cache_dir) / "thumbs-v1"
    assert any(thumbs.rglob("*.jpg"))
    window.ask_reset_folder = lambda _f: False  # type: ignore[method-assign]
    window.reset_folder()
    assert any(it.mark is Mark.KEEP for it in window.model.items)  # declined: nothing happened
    window.ask_reset_folder = lambda _f: True  # type: ignore[method-assign]
    window.reset_folder()
    qtbot.waitUntil(lambda: window.session is not None and window.metadata_settled, timeout=20000)
    assert all(it.mark is Mark.NONE and it.rating == 0 for it in window.model.items)
    assert all(m == (Mark.NONE, 0) for m in window.store.stored_marks(sample_folder).values())
    assert window.history is not None and not window.history.can_undo
    qtbot.waitUntil(lambda: window.grouping_settled, timeout=20000)
    assert window.grouping is not None  # grouped afresh
    assert sample_folder.exists() and any(sample_folder.iterdir())  # photo files untouched


def test_reset_everything_to_defaults(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    store = window.store
    store.set_setting("recent.folders", '[{"path": "/x", "opened": "2026-01-01T00:00:00"}]')
    window.gallery.set_thumb_size(320)
    window.set_sidebar_visible(False)
    window.registry.rebind("cull.keep", [chord("K")])
    window.apply_default_settings()
    assert window.gallery.thumb_size == 192
    assert not window.sidebar.isHidden()
    assert window.registry.binding("G", chord("P")).id == "cull.keep"
    assert store.get_setting("keys.custom") in (None, "{}")
    assert "/x" in store.get_setting("recent.folders")  # kept
