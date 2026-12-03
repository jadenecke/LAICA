"""Settings screen (FR-010e): auto-advance, optional full RAW processing for zoom, and
(feature 002) reopening the last folder at start; your own keyboard shortcuts and resetting
everything to the defaults."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from laica.core.session_store import SessionStore


class SettingsDialog(QDialog):
    shortcut_context = None  # widgets handle their own keys (Space toggles, Esc closes)

    def __init__(self, parent: QWidget, store: SessionStore, on_reset: Callable[[], None] | None = None,
                 on_shortcuts: Callable[[], None] | None = None,
                 faces_enabled: Callable[[], bool] | None = None,
                 on_toggle_faces: Callable[[], None] | None = None,
                 on_clear_people: Callable[[], None] | None = None) -> None:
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

        # Feature 005: face recognition (on by default, asked once) and deleting all people data
        self.faces = QCheckBox("Find and recognise people in photos (only on this computer)")
        self.faces.setChecked(bool(faces_enabled and faces_enabled()))
        if on_toggle_faces is not None:
            self.faces.toggled.connect(lambda _v: on_toggle_faces())
        lay.addWidget(self.faces)
        people_row = QHBoxLayout()
        people_row.setContentsMargins(28, 0, 0, 10)
        hint4 = QLabel("Face data stays in LAICA's own data folder.")
        hint4.setObjectName("dim")
        people_row.addWidget(hint4)
        people_row.addStretch(1)
        self.clear_people_button = QPushButton("Clear all people data…")
        self.clear_people_button.setToolTip("Removes all persons and faces of all folders; cannot be undone")
        if on_clear_people is not None:
            self.clear_people_button.clicked.connect(on_clear_people)
        people_row.addWidget(self.clear_people_button)
        lay.addLayout(people_row)

        row = QHBoxLayout()
        self.shortcuts_button = QPushButton("Keyboard shortcuts…")
        self.shortcuts_button.setToolTip("Change any shortcut to your own keys")
        if on_shortcuts is not None:
            self.shortcuts_button.clicked.connect(lambda: (self.accept(), on_shortcuts()))
        row.addWidget(self.shortcuts_button)
        row.addStretch(1)
        self.reset_button = QPushButton("Reset everything to defaults…")
        self.reset_button.setToolTip("All settings and keyboard shortcuts; culling progress is kept")
        if on_reset is not None:
            self.reset_button.clicked.connect(lambda: (on_reset(), self._reload()))
        row.addWidget(self.reset_button)
        lay.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        lay.addWidget(buttons)

    def _reload(self) -> None:
        """Show the values after a reset."""
        for box, key in ((self.auto_advance, "auto_advance"), (self.full_raw, "full_raw_zoom"),
                         (self.reopen_last, "startup.reopen_last")):
            box.blockSignals(True)
            box.setChecked(self.store.get_bool(key))
            box.blockSignals(False)
