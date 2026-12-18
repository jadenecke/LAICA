"""Settings (Mod+Comma): every switch and default in one place, in pages (General, View,
Comparison, Finish, Suggestions, AI and people). Changes apply at once and are remembered;
"Reset everything to defaults…" sets all of them (and the keyboard shortcuts) back.

History: FR-010e (001), reopening the last folder (002), people (005), suggestions (006),
subjects and the graphics card (007); feature 009 groups them in pages and adds the view,
comparison and Finish defaults."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from laica.core.models import THUMBNAIL_MAX, THUMBNAIL_MIN, THUMBNAIL_STEP
from laica.core.session_store import SessionStore

PAGES = ("General", "View", "Comparison", "Finish", "Suggestions", "AI and people", "Storage")


def _hint(text: str, indent: int = 28) -> QLabel:
    label = QLabel(text)
    label.setObjectName("dim")
    label.setWordWrap(True)
    label.setContentsMargins(indent, 0, 0, 10)
    return label


class SettingsDialog(QDialog):
    shortcut_context = None  # widgets handle their own keys (Space toggles, Esc closes)

    def __init__(self, parent: QWidget, store: SessionStore, on_reset: Callable[[], None] | None = None,
                 on_shortcuts: Callable[[], None] | None = None,
                 faces_enabled: Callable[[], bool] | None = None,
                 on_toggle_faces: Callable[[], None] | None = None,
                 on_clear_people: Callable[[], None] | None = None,
                 on_suggestions: Callable[[], None] | None = None,
                 on_subjects: Callable[[bool], None] | None = None,
                 on_setting: Callable[[str], None] | None = None,
                 on_download_models: Callable[[], None] | None = None,
                 on_delete_all: Callable[[], None] | None = None) -> None:
        super().__init__(parent)
        self.on_delete_all = on_delete_all
        self.store = store
        self.on_suggestions = on_suggestions or (lambda: None)
        self.on_setting = on_setting or (lambda _key: None)
        self.on_download_models = on_download_models
        self.faces_enabled = faces_enabled
        self.setWindowTitle("Settings")
        self.setModal(True)
        self.setMinimumSize(720, 480)
        self._switches: dict[str, QCheckBox] = {}  # preference → its switch (simple on / off ones)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 12)
        body = QHBoxLayout()
        body.setSpacing(14)
        self.nav = QListWidget()
        self.nav.setFixedWidth(160)
        self.nav.addItems(list(PAGES))
        self.pages = QStackedWidget()
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        body.addWidget(self.nav)
        body.addWidget(self.pages, 1)
        outer.addLayout(body, 1)

        self._general()
        self._view()
        self._comparison()
        self._finish()
        self._suggestions()
        self._ai(on_toggle_faces, on_clear_people, on_subjects)
        self._storage()
        self.nav.setCurrentRow(0)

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
        outer.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        outer.addWidget(buttons)

    # -- pages ---------------------------------------------------------------------------------

    def _page(self, title: str) -> QVBoxLayout:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        heading = QLabel(title)
        heading.setStyleSheet("font-weight: 600; font-size: 15px; margin-bottom: 6px;")
        lay.addWidget(heading)
        self.pages.addWidget(page)
        return lay

    def _switch(self, lay: QVBoxLayout, key: str, text: str, hint: str = "") -> QCheckBox:
        """An on / off preference: stored at once, then the window applies it."""
        box = QCheckBox(text)
        box.setChecked(self.store.get_bool(key))
        box.toggled.connect(lambda v: self._store(key, "true" if v else "false"))
        lay.addWidget(box)
        if hint:
            lay.addWidget(_hint(hint))
        self._switches[key] = box
        return box

    def _store(self, key: str, value: str) -> None:
        if self.store.read_only or self.store.get_setting(key) == value:
            return
        self.store.set_setting(key, value)
        self.on_setting(key)
        box = self._switches.get(key)
        if box is not None and box.isChecked() != self.store.get_bool(key):  # the window said no
            box.blockSignals(True)
            box.setChecked(self.store.get_bool(key))
            box.blockSignals(False)

    def _general(self) -> None:
        lay = self._page("General")
        self.auto_advance = self._switch(
            lay, "auto_advance", "Move to the next undecided photo after Keep or Reject",
            "Stars do not count as a decision. Shortcut: A.")
        self.subfolders = self._switch(
            lay, "folders.subfolders", "Include subfolders",
            "A folder opens with the photos of all its subfolders. Off: only the photos directly in "
            "it; decisions in subfolders are kept for later.")
        self.reopen_last = self._switch(
            lay, "startup.reopen_last", "Reopen the last folder at start",
            "Recent folders are also in File ▸ Open Recent (Shortcut: Mod+Shift+O).")
        self.full_raw = self._switch(
            lay, "full_raw_zoom", "Process full RAW for zoom",
            "When a RAW file's built-in preview is smaller than the photo, process the RAW in the "
            "background for a sharp 100% view. Uses more CPU; off by default.")
        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("Thumbnail size:"))
        self.thumb_size = QSlider(Qt.Orientation.Horizontal)
        self.thumb_size.setRange(THUMBNAIL_MIN, THUMBNAIL_MAX)
        self.thumb_size.setSingleStep(THUMBNAIL_STEP)
        self.thumb_size.setPageStep(THUMBNAIL_STEP)
        self.thumb_size.setValue(self.store.get_int("thumbnail_size"))
        self.thumb_size_label = QLabel(f"{self.thumb_size.value()} px")
        self.thumb_size.valueChanged.connect(self._thumb_size_changed)
        size_row.addWidget(self.thumb_size, 1)
        size_row.addWidget(self.thumb_size_label)
        lay.addLayout(size_row)
        lay.addWidget(_hint("Also with + and − in the gallery.", 0))
        lay.addStretch(1)

    def _thumb_size_changed(self, value: int) -> None:
        value = round(value / THUMBNAIL_STEP) * THUMBNAIL_STEP
        self.thumb_size_label.setText(f"{value} px")
        self._store("thumbnail_size", str(value))

    def _view(self) -> None:
        lay = self._page("View")
        self.groups = self._switch(lay, "view.groups", "Show groups as bands in the gallery",
                                   "Shortcut: Shift+G. Groups need the capture-time order.")
        self.folder_names = self._switch(
            lay, "groups.folder_names", "Folder name in group names",
            "Groups of photos in subfolders are named after their folder first (\u201cCard10 - 14-30 Series 1\u201d), "
            "also when the folders are not separated. Your own names are never changed.")
        self.group_gallery = self._switch(lay, "view.group_gallery", "Group gallery: a row per group",
                                          "Shortcut: G. For picking the best photo of each group.")
        self.sidebar = self._switch(lay, "view.sidebar", "Sidebar with photo information", "Shortcut: I.")
        self.key_hints = self._switch(lay, "view.key_hints", "Key hints in the bottom-left corner", "Shortcut: H.")
        self.type_badges = self._switch(lay, "view.type_badges", "Type badges on the thumbnails (RAW, HDR, panorama…)")
        self.mask_switch = self._switch(lay, "view.sharpness_mask", "Sharpness mask in the large view and comparison",
                                 "Shortcut: Shift+S.")
        self.mask_contrast = QCheckBox("Sharpness mask in magenta (easier to see on bright, green photos)")
        self.mask_contrast.toggled.connect(
            lambda v: self._set("view.sharpness_mask_colour", "contrast" if v else "accent"))
        lay.addWidget(self.mask_contrast)
        lay.addStretch(1)

    def _comparison(self) -> None:
        lay = self._page("Comparison")
        self.link_zoom = self._switch(
            lay, "compare.link_zoom", "Zoom all photos together",
            "Off: each photo zooms and pans on its own. Shortcut in the comparison: L.")
        stars_row = QHBoxLayout()
        stars_row.addWidget(QLabel("Compare photos with at least:"))
        self.compare_stars = QComboBox()
        for n in range(1, 6):
            self.compare_stars.addItem("★" * n, n)
        self.compare_stars.setCurrentIndex(max(0, min(4, self.store.get_int("compare.min_rating") - 1)))
        self.compare_stars.currentIndexChanged.connect(
            lambda _i: self._store("compare.min_rating", str(self.compare_stars.currentData())))
        stars_row.addWidget(self.compare_stars)
        stars_row.addStretch(1)
        lay.addLayout(stars_row)
        lay.addWidget(_hint("Without a selection the comparison starts with the group's photos rated this "
                            "high; then the kept ones, then all. In the comparison: Shift+1–5, Shift+0.", 0))
        lay.addStretch(1)

    def _finish(self) -> None:
        lay = self._page("Finish")
        lay.addWidget(_hint("How the Finish overview starts (Mod+Enter). You can switch each part there too.", 0))
        self.finish_export = self._switch(lay, "finish.export_on", "Export the kept photos",
                                          "In the overview: Alt+E.")
        self.finish_trash = self._switch(lay, "finish.trash_on", "Move the rejected photos to the Trash",
                                         "In the overview: Alt+T.")
        self.finish_prefix = self._switch(
            lay, "finish.prefix", "Name exported files by date and number",
            "For example 2026-06-01_0001_DSCF1234.RAF; the number runs on per export folder. "
            "Files in the shoot folder keep their names. In the overview: Alt+N.")
        target_title = QLabel("Export folders are created in:")
        lay.addWidget(target_title)
        target_row = QHBoxLayout()
        target_row.setContentsMargins(0, 0, 0, 0)
        self.target_label = QLabel()
        self.target_label.setWordWrap(True)
        target_row.addWidget(self.target_label, 1)
        self.target_choose = QPushButton("Choose…")
        self.target_choose.clicked.connect(self._choose_target_parent)
        target_row.addWidget(self.target_choose)
        self.target_clear = QPushButton("Next to the shoot")
        self.target_clear.setToolTip("Export folders next to the shoot folder")
        self.target_clear.clicked.connect(lambda: self._set_target_parent(""))
        target_row.addWidget(self.target_clear)
        lay.addLayout(target_row)
        lay.addWidget(_hint("Each finish remembers the folder it exported into.", 0))
        self._show_target_parent()
        lay.addStretch(1)

    def _show_target_parent(self) -> None:
        parent = self.store.get_setting("export.last_target_parent") or ""
        self.target_label.setText(parent if parent else "Next to the shoot folder")
        self.target_clear.setEnabled(bool(parent))

    def _choose_target_parent(self) -> None:
        start = self.store.get_setting("export.last_target_parent") or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Export folders are created in", start)
        if chosen:
            self._set_target_parent(chosen)

    def _set_target_parent(self, path: str) -> None:
        self._store("export.last_target_parent", path)
        self._show_target_parent()

    def _suggestions(self) -> None:
        from laica.core.rejects import LABELS, Reason

        lay = self._page("Suggestions")
        lay.addWidget(_hint("Suggestions never remove anything: you reject them, or take them back.", 0))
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
        grid.setContentsMargins(0, 6, 0, 6)
        self.reasons: dict[str, QCheckBox] = {}
        shown = [r for r in Reason if r not in (Reason.DUPLICATE, Reason.EYES_CLOSED)]  # eyes: no licensed model
        for i, reason in enumerate(shown):
            box = QCheckBox(LABELS[reason])
            box.toggled.connect(lambda _v: self._save_reasons())
            grid.addWidget(box, i // 2, i % 2)
            self.reasons[reason.value] = box
        lay.addLayout(grid)
        self.duplicates = QCheckBox("Weaker near-duplicates of bursts in every group")
        self.duplicates.toggled.connect(lambda v: self._set("rejects.duplicates", "true" if v else "false"))
        lay.addWidget(self.duplicates)
        lay.addWidget(_hint("For one group, Mod+Shift+D compares the whole group with its sharpest photo."))
        self._load_suggestions()
        lay.addStretch(1)

    def _show_models_status(self) -> None:
        import math

        from laica.imaging import model_download

        missing = model_download.missing()
        if missing:
            mb = math.ceil(model_download.total_bytes(missing) / 1e6)
            self.models_status.setText(f"The description models are not on this computer (about {mb} MB).")
        else:
            self.models_status.setText("The description models are installed.")
        self.download_models_button.setEnabled(bool(missing) and self.on_download_models is not None)

    def _download_models(self) -> None:
        if self.on_download_models is not None:
            self.on_download_models()
        self._show_models_status()

    def _storage(self) -> None:
        """Every file and folder LAICA created on this computer, and deleting them all (reset)."""
        from laica.platform import app_files
        from laica.platform.reveal import reveal
        from laica.ui.reset_dialog import files_tree

        lay = self._page("Storage")
        lay.addWidget(_hint("LAICA writes only these files, in its own folders (never into your photo "
                            "folders). Anonymous datasets are stored where you saved them and are not "
                            "listed here.", 0))
        files = app_files.inventory()
        self.storage_tree = files_tree(files)
        lay.addWidget(self.storage_tree, 1)
        ours = sum(f.size for f in files if f.ours)
        lay.addWidget(_hint(f"Together {app_files.human_size(ours)}.", 0))
        row = QHBoxLayout()
        for label, folder in (("Show data folder", app_files.folders()[0]),
                              ("Show cache folder", app_files.folders()[1])):
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, f=folder: reveal(f))
            row.addWidget(b)
        row.addStretch(1)
        self.delete_all_button = QPushButton("Delete all LAICA data…")
        self.delete_all_button.setToolTip("Reset LAICA completely: asks first, then deletes the files listed here")
        if self.on_delete_all is not None:
            on_delete_all = self.on_delete_all

            def delete_all() -> None:
                self.accept()
                on_delete_all()

            self.delete_all_button.clicked.connect(delete_all)
        row.addWidget(self.delete_all_button)
        lay.addLayout(row)

    def _ai(self, on_toggle_faces: Callable[[], None] | None, on_clear_people: Callable[[], None] | None,
            on_subjects: Callable[[bool], None] | None) -> None:
        lay = self._page("AI and people")
        lay.addWidget(_hint("Everything runs only on this computer.", 0))
        # Feature 005: face recognition (on by default, asked once) and deleting all people data
        self.faces = QCheckBox("Find and recognise people in photos")
        self.faces.setChecked(bool(self.faces_enabled and self.faces_enabled()))
        if on_toggle_faces is not None:
            self.faces.toggled.connect(lambda _v: on_toggle_faces())
        lay.addWidget(self.faces)
        people_row = QHBoxLayout()
        people_row.setContentsMargins(28, 0, 0, 10)
        people_row.addWidget(_hint("Face data stays in LAICA's own data folder.", 0))
        people_row.addStretch(1)
        self.clear_people_button = QPushButton("Clear all people data…")
        self.clear_people_button.setToolTip("Removes all persons and faces of all folders; cannot be undone")
        if on_clear_people is not None:
            self.clear_people_button.clicked.connect(on_clear_people)
        people_row.addWidget(self.clear_people_button)
        lay.addLayout(people_row)

        # Feature 007: subjects and objects (FR-014)
        self.subjects = QCheckBox("Recognise subjects and objects")
        self.subjects.setChecked(self.store.get_bool("subjects.enabled"))
        if on_subjects is not None:
            self.subjects.toggled.connect(on_subjects)
        lay.addWidget(self.subjects)
        lay.addWidget(_hint("Used for “Subject out of focus”, for grouping, for the frames and to find photos by object."))

        # Feature 010: descriptions (search by text) and content names of groups
        self.describe = self._switch(
            lay, "descriptions.enabled", "Describe photos (search by text, similar photos)",
            "An English description of each photo in the sidebar; Mod+F also searches the descriptions.")
        self.group_names = self._switch(lay, "descriptions.group_names", "Name groups by their content",
                                        "Your own group names always stay.")
        models_row = QHBoxLayout()
        models_row.setContentsMargins(28, 0, 0, 10)
        self.models_status = _hint("", 0)
        models_row.addWidget(self.models_status)
        models_row.addStretch(1)
        self.download_models_button = QPushButton("Download models…")
        self.download_models_button.setToolTip("Asks first; nothing about your photos is sent")
        self.download_models_button.clicked.connect(self._download_models)
        models_row.addWidget(self.download_models_button)
        lay.addLayout(models_row)
        self._show_models_status()

        # The graphics card for the AI models (constitution V)
        from laica.imaging import accelerator

        gpu = accelerator.gpu_name()
        self.gpu = QCheckBox("Use the graphics card for AI models when available")
        self.gpu.setChecked(accelerator.wants_gpu(self.store.get_setting("ai.accelerator")))
        self.gpu.setEnabled(gpu is not None)
        self.gpu.toggled.connect(lambda on: self.store.set_setting("ai.accelerator",
                                                                   accelerator.AUTO if on else accelerator.CPU))
        lay.addWidget(self.gpu)
        lay.addWidget(_hint(f"Found: {gpu}. Subjects and objects are recognised there; falls back to the processor "
                            "on any problem." if gpu else "No usable graphics card found: the processor is used."))
        lay.addStretch(1)

    # -- suggestions ---------------------------------------------------------------------------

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
        widgets: list[QWidget] = [*self._switches.values(), self.thumb_size, self.compare_stars,
                                  self.subjects, self.faces]
        for w in widgets:
            w.blockSignals(True)
        for key, box in self._switches.items():
            box.setChecked(self.store.get_bool(key))
        self.thumb_size.setValue(self.store.get_int("thumbnail_size"))
        self.thumb_size_label.setText(f"{self.thumb_size.value()} px")
        self.compare_stars.setCurrentIndex(max(0, min(4, self.store.get_int("compare.min_rating") - 1)))
        self.subjects.setChecked(self.store.get_bool("subjects.enabled"))
        self.faces.setChecked(bool(self.faces_enabled and self.faces_enabled()))
        for w in widgets:
            w.blockSignals(False)
        self._show_target_parent()
