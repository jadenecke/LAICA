"""Application setup and wiring."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from laica import __version__
from laica.core.session_store import SessionStore
from laica.platform.paths import app_data_dir
from laica.ui.main_window import MainWindow
from laica.ui.shortcuts import ActionRegistry
from laica.ui.theme import apply_theme, warm_fonts


def create_app(argv: list[str] | None = None) -> QApplication:
    # Shorter GIL switch interval: the GUI thread gets its turn quickly even while worker
    # threads run pure-Python code (EXIF parsing) — keeps input and painting responsive.
    sys.setswitchinterval(0.001)
    app = QApplication.instance()
    if app is None:
        app = QApplication(argv if argv is not None else sys.argv)
    assert isinstance(app, QApplication)
    app.setApplicationName("LAICA")
    app.setApplicationVersion(__version__)
    apply_theme(app)
    warm_fonts(app)
    return app


def create_window(store: SessionStore | None = None) -> MainWindow:
    app = QApplication.instance()
    assert app is not None
    store = store or SessionStore(app_data_dir() / "sessions.sqlite3")
    registry = ActionRegistry()
    window = MainWindow(store, registry)
    app.installEventFilter(registry)
    window._registry_filter_owner = app  # type: ignore[attr-defined]
    return window


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = create_app(argv)
    window = create_window()
    window.show()
    folder = next((a for a in argv[1:] if not a.startswith("-")), None)
    if folder and hasattr(window, "open_folder"):
        window.open_folder(Path(folder))
    return app.exec()
