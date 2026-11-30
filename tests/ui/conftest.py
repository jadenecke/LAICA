"""UI test fixtures: a main window wired like the real app, plus helpers to wait for loading."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.session_store import SessionStore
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
    apply_theme(app)  # type: ignore[arg-type]
    store = SessionStore(tmp_path / "sessions.sqlite3")
    registry = ActionRegistry()
    w = MainWindow(store, registry)
    app.installEventFilter(registry)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    yield w
    app.removeEventFilter(registry)
    w.shutdown()
    w.close()
    store.close()


def open_and_wait(qtbot, window: MainWindow, folder: Path, timeout: int = 10000) -> None:  # noqa: ANN001
    window.open_folder(folder)
    qtbot.waitUntil(lambda: window.session is not None and window.session.folder_path == folder.resolve(),
                    timeout=timeout)
    qtbot.waitUntil(lambda: window.metadata_settled, timeout=timeout)
    window.jobs.wait_idle(timeout / 1000)
    QApplication.processEvents()


def press(qtbot, window: MainWindow, key: Qt.Key, modifier: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:  # noqa: ANN001
    target = QApplication.focusWidget() or window
    qtbot.keyClick(target, key, modifier)
    QApplication.processEvents()
