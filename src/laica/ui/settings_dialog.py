"""Settings screen (FR-010e): auto-advance, optional full RAW processing for zoom, and
(feature 002) reopening the last folder at start; your own keyboard shortcuts and resetting
everything to the defaults."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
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
                 on_clear_people: Callable[[], None] | None = None,
                 on_suggestions: Callable[[], None] | None = None,
                 on_subjects: Callable[[bool], None] | None = None) -> None:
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

        # Feature 007: subjects and objects (FR-014)
        self.subjects = QCheckBox("Recognise subjects and objects (only on this computer)")
        self.subjects.setChecked(store.get_bool("subjects.enabled"))
        if on_subjects is not None:
            self.subjects.toggled.connect(on_subjects)
        lay.addWidget(self.subjects)
        hint5 = QLabel("Used for “Subject out of focus”, for grouping, for the frames and to find photos by object.")
        hint5.setObjectName("dim")
        hint5.setWordWrap(True)
        hint5.setContentsMargins(28, 0, 0, 10)
        lay.addWidget(hint5)

        # The graphics card for the AI models (constitution V)
        from laica.imaging import accelerator

        gpu = accelerator.gpu_name()
        self.gpu = QCheckBox("Use the graphics card for AI models when available")
        self.gpu.setChecked(accelerator.wants_gpu(store.get_setting("ai.accelerator")))
        self.gpu.setEnabled(gpu is not None)
        self.gpu.toggled.connect(lambda on: store.set_setting("ai.accelerator",
                                                              accelerator.AUTO if on else accelerator.CPU))
        lay.addWidget(self.gpu)
        hint6 = QLabel(f"Found: {gpu}. Subjects and objects are recognised there; falls back to the processor "
                       "on any problem." if gpu else "No usable graphics card found: the processor is used.")
        hint6.setObjectName("dim")
        hint6.setWordWrap(True)
        hint6.setContentsMargins(28, 0, 0, 10)
        lay.addWidget(hint6)

        # Feature 006: suggested rejects — level, reasons, near-duplicates, sharpness mask colour
        from laica.core.rejects import LABELS, Reason

        self.on_suggestions = on_suggestions or (lambda: None)
        title = QLabel("Suggested to remove")
        title.setStyleSheet("font-weight: 600; margin-top: 6px;")
        lay.addWidget(title)
        level_row = QHBoxLayout()
        level_row.setContentsMargins(0, 0, 0, 0)
        level_row.addWidget(QLabel("How eager:"))
        self.level = QComboBox()
        for value, text in (("cautious", "Cautious — only clear failures"), ("normal", "Normal — also borderline photos"),
                            ("off", "Off — no suggestions")):
            self.level.addItem(text, value)
        self.level.currentIndexChanged.connect(lambda _i: self._set("rejects.level", str(self.level.currentData())))
        level_row.addWidget(self.level, 1)
        lay.addLayout(level_row)
        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 0)
        self.reasons: dict[str, QCheckBox] = {}
        shown = [r for r in Reason if r not in (Reason.DUPLICATE, Reason.EYES_CLOSED)]  # eyes: no licensed model
        for i, reason in enumerate(shown):
            box = QCheckBox(LABELS[reason])
            box.toggled.connect(lambda _v: self._save_reasons())
            grid.addWidget(box, i // 2, i % 2)
            self.reasons[reason.value] = box
        lay.addLayout(grid)
        self.duplicates = QCheckBox("Weaker near-duplicates of bursts in every group (a whole group: ⌘⇧D / Ctrl+Shift+D)")
        self.duplicates.toggled.connect(lambda v: self._set("rejects.duplicates", "true" if v else "false"))
        lay.addWidget(self.duplicates)
        self.mask_contrast = QCheckBox("Sharpness mask in magenta (easier to see on bright, green photos)")
        self.mask_contrast.toggled.connect(
            lambda v: self._set("view.sharpness_mask_colour", "contrast" if v else "accent"))
        lay.addWidget(self.mask_contrast)
        hint5 = QLabel("Suggestions never remove anything: you reject them, or take them back.")
        hint5.setObjectName("dim")
        hint5.setContentsMargins(0, 0, 0, 10)
        lay.addWidget(hint5)
        self._load_suggestions()

        row = QHBoxLayout()
        self.shortcuts_button = QPushButton("Keyboard shortcuts…")
        self.shortcuts_button.setToolTip("Change any shortcut to your own keys")
        if on_shortcuts is not None:
            def open_shortcuts() -> None:
                self.accept()
                on_shortcuts()

            self.shortcuts_button.clicked.connect(open_shortcuts)
        row.addWidget(self.shortcuts_button)
        row.addStretch(1)
        self.reset_button = QPushButton("Reset everything to defaults…")
        self.reset_button.setToolTip("All settings and keyboard shortcuts; culling progress is kept")
        if on_reset is not None:
            def reset() -> None:
                on_reset()
                self._reload()

            self.reset_button.clicked.connect(reset)
        row.addWidget(self.reset_button)
        lay.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        lay.addWidget(buttons)

    def _set(self, key: str, value: str) -> None:
        if self.store.get_setting(key) != value:
            self.store.set_setting(key, value)
            self.on_suggestions()

    def _save_reasons(self) -> None:
        off = ",".join(r for r, box in self.reasons.items() if not box.isChecked())
        self._set("rejects.off", off)

    def _load_suggestions(self) -> None:
        widgets = [self.level, self.duplicates, self.mask_contrast, *self.reasons.values()]
        for w in widgets:
            w.blockSignals(True)
        level = self.store.get_setting("rejects.level") or "cautious"
        self.level.setCurrentIndex(max(0, self.level.findData(level)))
        off = set((self.store.get_setting("rejects.off") or "").split(","))
        for r, box in self.reasons.items():
            box.setChecked(r not in off)
        self.duplicates.setChecked(self.store.get_bool("rejects.duplicates"))
        self.mask_contrast.setChecked(self.store.get_setting("view.sharpness_mask_colour") == "contrast")
        for w in widgets:
            w.blockSignals(False)

    def _reload(self) -> None:
        """Show the values after a reset."""
        self._load_suggestions()
        for box, key in ((self.auto_advance, "auto_advance"), (self.full_raw, "full_raw_zoom"),
                         (self.reopen_last, "startup.reopen_last")):
            box.blockSignals(True)
            box.setChecked(self.store.get_bool(key))
            box.blockSignals(False)
