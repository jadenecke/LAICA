"""Settings screen (FR-010e): auto-advance, optional full RAW processing for zoom, and
(feature 002) reopening the last folder at start."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget

from laica.core.session_store import SessionStore


class SettingsDialog(QDialog):
    shortcut_context = None  # widgets handle their own keys (Space toggles, Esc closes)

    def __init__(self, parent: QWidget, store: SessionStore) -> None:
        super().__init__(parent)
        self.store = store
        self.setWindowTitle("Settings")
        self.setModal(True)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 14)
        lay.setSpacing(6)

        self.auto_advance = QCheckBox("Move to the next photo after Keep or Reject")
        self.auto_advance.setChecked(store.get_bool("auto_advance"))
        self.auto_advance.toggled.connect(lambda v: store.set_setting("auto_advance", "true" if v else "false"))
        lay.addWidget(self.auto_advance)
        hint1 = QLabel("Shortcut: A")
        hint1.setObjectName("dim")
        hint1.setContentsMargins(28, 0, 0, 10)
        lay.addWidget(hint1)

        self.full_raw = QCheckBox("Process full RAW for zoom")
        self.full_raw.setChecked(store.get_bool("full_raw_zoom"))
        self.full_raw.toggled.connect(lambda v: store.set_setting("full_raw_zoom", "true" if v else "false"))
        lay.addWidget(self.full_raw)
        hint2 = QLabel(
            "When a RAW file's built-in preview is smaller than the photo, process the RAW in the "
            "background for a sharp 100% view. Uses more CPU; off by default."
        )
        hint2.setObjectName("dim")
        hint2.setWordWrap(True)
        hint2.setContentsMargins(28, 0, 0, 10)
        lay.addWidget(hint2)

        self.reopen_last = QCheckBox("Reopen the last folder at start")
        self.reopen_last.setChecked(store.get_bool("startup.reopen_last"))
        self.reopen_last.toggled.connect(
            lambda v: store.set_setting("startup.reopen_last", "true" if v else "false"))
        lay.addWidget(self.reopen_last)
        hint3 = QLabel("Recent folders are also in File ▸ Open Recent (Shortcut: Mod+Shift+O).")
        hint3.setObjectName("dim")
        hint3.setWordWrap(True)
        hint3.setContentsMargins(28, 0, 0, 10)
        lay.addWidget(hint3)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        lay.addWidget(buttons)
