"""UI test fixtures: a main window wired like the real app, plus helpers to wait for loading."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from laica.core.session_store import SessionStore
from laica.ui import gc_guard
from laica.ui.main_window import MainWindow
from laica.ui.shortcuts import ActionRegistry
from laica.ui.theme import apply_theme
from tests.tools.make_sample_folder import make_sample_folder


@pytest.fixture
def sample_folder(tmp_path: Path) -> Path:
    return make_sample_folder(tmp_path / "sample", pairs=6, raw_only=2, jpeg_only=2, sidecars=3,
                              size=(400, 266))


@pytest.fixture
def window(qtbot, tmp_path: Path) -> Iterator[MainWindow]:  # noqa: ANN001
    app = QApplication.instance()
    assert app is not None
    import sys

    sys.setswitchinterval(0.001)  # as in laica.app.create_app
    if app.property("laica_themed") is None:  # once: re-styling repolishes every widget alive
        apply_theme(app)  # type: ignore[arg-type]
        app.setProperty("laica_themed", True)
    store = SessionStore(tmp_path / "sessions.sqlite3")
    # Feature 006: no suggested rejects unless a test asks (the synthetic photos are flat, so they
    # would all be suggested and move to the end of the gallery).
    store.set_setting("rejects.level", "off")
    # Feature 015: synthetic photos often share one image (only EXIF differs) and really are exact
    # duplicates; the "Duplicate" reason is off unless a test asks for it.
    store.set_setting("rejects.off", "COPY")
    # Feature 007: no subject analysis unless a test asks (tests store synthetic results instead).
    store.set_setting("subjects.enabled", "false")
    store.set_setting("descriptions.enabled", "false")  # feature 010: tests that need it store results
    gc_guard.install(app)  # as in laica.app.create_app
    registry = ActionRegistry()
    w = MainWindow(store, registry)
    w._consent_override = False  # feature 005: no face analysis unless a test asks for it
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    yield w
    w.shutdown()
    w.close()
    w.deleteLater()  # closed windows would otherwise pile up for the whole session
    QApplication.processEvents()
    store.close()


def open_and_wait(qtbot, window: MainWindow, folder: Path, timeout: int = 10000) -> None:  # noqa: ANN001
    window.open_folder(folder)
    try:
        qtbot.waitUntil(lambda: window.session is not None and window.session.folder_path == folder.resolve(),
                        timeout=timeout)
    except Exception:
        import faulthandler
        import sys

        print(f"\n--- folder did not open in time; empty page says: {window.empty_label.text()!r}; "
              f"status: {window.statusBar().currentMessage()!r}; generation {window._generation} ---",  # noqa: SLF001
              file=sys.stderr)
        faulthandler.dump_traceback(all_threads=True)
        raise
    qtbot.waitUntil(lambda: window.metadata_settled, timeout=timeout)
    window.jobs.wait_idle(timeout / 1000)
    QApplication.processEvents()


def press(qtbot, window: MainWindow, key: Qt.Key, modifier: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:  # noqa: ANN001
    send_key(qtbot, window, key, modifier)


def send_key(qtbot, window: QWidget, key: Qt.Key, modifier: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,  # noqa: ANN001
             text: str | None = None) -> None:
    """A key press as the system delivers it: to the native window, then the focused widget.

    The shortcut registry filters the native window, so keys sent straight to a widget (as
    ``qtbot.keyClick(widget, ...)`` does) would bypass it. ``window`` may be any widget; its
    top-level window (or the active modal dialog) receives the key.
    """
    modal = QApplication.activeModalWidget()
    top = modal if modal is not None else window.window()
    handle = top.windowHandle()
    assert handle is not None
    if text is None:
        QTest.keyClick(handle, key, modifier)
    else:
        QTest.sendKeyEvent(QTest.KeyAction.Click, handle, key, text, modifier)
    QApplication.processEvents()
