"""Application setup and wiring."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from laica import __version__
from laica.core.session_store import SessionStore
from laica.platform.paths import app_data_dir
from laica.ui import gc_guard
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
    gc_guard.install(app)
    return app


def create_window(store: SessionStore | None = None) -> MainWindow:
    app = QApplication.instance()
    assert app is not None
    store = store or SessionStore(app_data_dir() / "sessions.sqlite3")
    registry = ActionRegistry()
    window = MainWindow(store, registry)
    return window


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    # Feature 014 (contracts/build-and-selfcheck.md): no window for these two.
    if "--version" in argv[1:]:
        print(f"LAICA {__version__}")
        return 0
    if "--self-check" in argv[1:]:
        from laica import selfcheck

        return selfcheck.run()
    app = create_app(argv)
    window = create_window()
    window.show()
    QTimer.singleShot(0, lambda: window.offer_model_download(startup=True))  # feature 010
    # Feature 013: --anonymous-dataset FILE continues a dataset (recorded nowhere).
    dataset = None
    if "--anonymous-dataset" in argv[1:]:
        i = argv.index("--anonymous-dataset")
        dataset = argv[i + 1] if i + 1 < len(argv) else None
        argv = argv[:i] + argv[i + 2:]
    folder = next((a for a in argv[1:] if not a.startswith("-")), None)
    if dataset:
        window.open_anonymous_dataset(Path(dataset))
    elif folder:
        window.open_folder(Path(folder))
    elif window.store.get_bool("startup.reopen_last"):
        window.reopen_last_folder()
    return app.exec()
