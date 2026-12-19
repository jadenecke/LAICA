"""Main window: layout, actions, contexts, settings and events. The areas (folder loading, groups,
stacks, large view, decisions and filters, sidebar, people, analysis) are mixins in
``laica.ui.window`` (feature 008)."""

from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Callable, Hashable
from functools import partial
from pathlib import Path
from typing import Any

from PySide6.QtCore import QModelIndex, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from laica.core.faces import FilterMode, PersonFilter
from laica.core.folders import Scope, folder_order_key
from laica.core.grouping import Grouping
from laica.core.history import DecisionHistory, rating_change
from laica.core.models import (
    ExposureInfo,
    Fingerprint,
    FolderSession,
    Item,
    ItemMetadata,
    Mark,
    PanoPair,
    SortOrder,
    Stack,
)
from laica.core.people_store import PeopleStore
from laica.core.scanner import ScanResult
from laica.core.session_store import SessionStore
from laica.core.similarity import Descriptor
from laica.imaging.decode_pool import (
    analysis_pool,
    describe_pool,
    shared_pool,
)
from laica.imaging.prefetch import JobScheduler, PreviewScheduler, Priority
from laica.imaging.raw_develop import RawDeveloper
from laica.imaging.thumbnail_cache import DEFAULT_MEMORY_BYTES, ByteLRU, cache_key
from laica.platform import reveal
from laica.platform.paths import app_cache_dir
from laica.ui.compare_view import CompareView
from laica.ui.descriptions import DescriptionsController
from laica.ui.duplicates import DuplicatesController
from laica.ui.folder_watcher import FolderWatcher
from laica.ui.gallery_model import (
    TYPE_FILTERS,
    GalleryFilterProxy,
    GalleryModel,
)
from laica.ui.gallery_view import GalleryView
from laica.ui.help_dialogs import AboutDialog, QuickStartDialog
from laica.ui.key_hints import KeyHints
from laica.ui.loupe_view import (
    LoupeView,
)
from laica.ui.model_download import ModelDownloadController
from laica.ui.people import PeopleController
from laica.ui.people_board import PeopleBoardDialog
from laica.ui.qt_util import GuiBridge
from laica.ui.rejects import RejectsController
from laica.ui.restore_banner import RestoreBanner
from laica.ui.shortcut_overlay import ShortcutOverlay
from laica.ui.shortcut_reference import ShortcutReference
from laica.ui.shortcuts import ALL_CONTEXTS, IS_MAC, ActionRegistry, B, C, G, K, L, P, R
from laica.ui.sidebar import Sidebar
from laica.ui.status_items import StatusPanel, TaskTracker
from laica.ui.subjects import SubjectsController
from laica.ui.toast import Toast
from laica.ui.window.analysis import AnalysisMixin
from laica.ui.window.common import (
    ANALYSIS_JOBS,
    ANALYSIS_KINDS,
    BACKGROUND_ACTIVE,
    COMPARE_PAGE,
    DESC_DEFER_MS,
    DEVELOP_DELAY_MS,
    EMPTY_PAGE,
    EXPOSURE_DELAY_MS,
    GALLERY_PAGE,
    LOUPE_PAGE,
    REGROUP_DELAY_MS,
    InfoBanner,
)
from laica.ui.window.decisions import DecisionsMixin
from laica.ui.window.folder import FolderMixin
from laica.ui.window.groups import GroupsMixin
from laica.ui.window.people import PeopleMixin
from laica.ui.window.sidebar import SidebarMixin
from laica.ui.window.stacks import StacksMixin
from laica.ui.window.viewer import ViewerMixin

__all__ = ["COMPARE_PAGE", "EMPTY_PAGE", "GALLERY_PAGE", "LOUPE_PAGE", "MainWindow"]


class MainWindow(FolderMixin, GroupsMixin, StacksMixin, ViewerMixin, DecisionsMixin, SidebarMixin, PeopleMixin, AnalysisMixin, QMainWindow):
    def __init__(self, store: SessionStore, registry: ActionRegistry) -> None:
        super().__init__()
        self.store = store
        self.registry = registry
        self.registry.context_provider = self.active_contexts
        self.setWindowTitle("LAICA")
        self.resize(1280, 820)
        self.setAcceptDrops(True)

        self.session: FolderSession | None = None
        self._shut_down = False
        self.metadata_settled = False  # metadata read, saved and the capture-time order applied
        self.history: DecisionHistory | None = None
        self.restore_banner: RestoreBanner | None = None
        self.trash_factory: Callable[[], object] | None = None  # tests inject a recording trash
        self._finish_dialog: Any = None
        self.last_finalize_result: object | None = None
        self._generation = 0
        self._pending_meta: set[str] = set()
        self._meta_batches: dict[str, list[str]] = {}  # first item key → batch item keys
        self.bridge = GuiBridge()
        # Pure-Python EXIF parsing and off-screen thumbnails hold the GIL part of the time; capping
        # them keeps painting and input responsive (research R6, FR-030).
        self.jobs = JobScheduler(self._on_job_result_thread, limits={"meta": 2, "analysis": ANALYSIS_JOBS},
                                 groups=dict.fromkeys(ANALYSIS_KINDS, "analysis"),
                                 yield_to=(Priority.VIEWER_NEIGHBOUR, Priority.OFFSCREEN),
                                 background=(Priority.OFFSCREEN, BACKGROUND_ACTIVE))
        self.previews = PreviewScheduler(self.jobs, self._load_preview_job)
        # 512 px thumbnails: on disk (written by the decode processes) and in memory here.
        self.thumb_cache_dir: str | None = str(app_cache_dir())  # None in anonymous sessions
        self.thumb_memory: ByteLRU[str, QImage] = ByteLRU(DEFAULT_MEMORY_BYTES, lambda q: q.sizeInBytes())
        # Thumbnails and metadata are decoded in worker processes (research R6): the
        # scheduler's threads only wait for them, so the GUI thread keeps the interpreter.
        self.decode_pool = shared_pool()
        self.decode_pool.warm()
        # Faces, quality and subjects: one low-priority process of their own (feature 007 perf)
        self.analysis_pool = analysis_pool()
        self.describe_pool = describe_pool()  # feature 010: the description models once
        self._result_handlers: dict[str, Callable[[Hashable, Any], None]] = {
            "preview": self._on_preview_result,
            "meta": self._on_metadata_result,
            "info": self._on_exposure_result,
            "desc": self._on_descriptor_result,
            "face": lambda key, result: self.people.on_result(key, result),
            "quality": lambda key, result: self.rejects.on_result(key, result),
            "focus": lambda key, result: self.rejects.on_focus(key, result),
            "subjects": lambda key, result: self.subjects.on_result(key, result),
            "subject_focus": lambda key, result: self.subjects.on_focus(key, result),
            "describe": lambda key, result: self.descriptions.on_result(key, result),
            "describe_text": lambda key, result: self.descriptions.on_text_vector(key, result),
            "pano": self._on_pano_result,
            "dups": lambda key, result: self.duplicates.on_result(key, result),
            "mask": self._on_mask_result,
        }
        # Exposure data for the sidebar: read on demand, kept in memory (H7).
        self.exposure_cache: OrderedDict[str, ExposureInfo] = OrderedDict()
        self.exposure_requests = 0
        # Photo groups (feature 003): the folder's grouping and the similarity descriptors.
        self.grouping: Grouping | None = None
        self.descriptors: dict[str, Descriptor | None] = {}  # analysed photos (None: unreadable)
        # Feature 004: the folder's stacks, dissolved member sets, cached panorama shifts.
        self.stacks: list[Stack] = []
        self.dismissed: set[frozenset[str]] = set()
        self.pano_pairs: dict[tuple[str, str], PanoPair] = {}
        self.scope = Scope.TREE  # feature 012: whole tree or the folder's own photos (this opening)
        self.scan: ScanResult | None = None  # feature 012: the last scan's folders (watcher, folder box)
        self._pano_pending: set[tuple[str, str]] = set()
        self._pano_batches: dict[str, list[tuple[str, str]]] = {}
        self._pano_buffer: list[PanoPair] = []
        self._desc_pending: set[str] = set()
        self._desc_deferred = False  # feature 008: the analysis waits for the large view's photos
        self._desc_batches: dict[str, list[str]] = {}
        self._desc_buffer: list[tuple[str, str, Descriptor]] = []
        self._grouping_busy = False
        self._grouping_again = False
        self._grouping_epoch = 0  # bumped by user edits: a suggestion computed before is dropped
        from concurrent.futures import ThreadPoolExecutor

        # Saves of suggestions run off the GUI thread, one after another, in order.
        self._persist_queue = ThreadPoolExecutor(max_workers=1, thread_name_prefix="laica-groups")

        # -- layout ------------------------------------------------------------------------
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.banner_slot = QVBoxLayout()
        self.banner_slot.setContentsMargins(0, 0, 0, 0)
        self.banner_slot.setSpacing(0)
        layout.addLayout(self.banner_slot)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        layout.addLayout(body, 1)
        self.stack = QStackedWidget(central)
        body.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.empty_label = QLabel(self.stack)
        self.empty_label.setObjectName("dim")
        self.empty_label.setStyleSheet("font-size: 15px;")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.stack.addWidget(self.empty_label)

        self.model = GalleryModel()
        self.model.request_thumbnail = self._request_thumbnail
        self.model.groups_enabled = self.store.get_bool("view.groups")
        self.proxy = GalleryFilterProxy()
        self.proxy.setSourceModel(self.model)
        self.gallery = GalleryView(self.proxy, self.store.get_int("thumbnail_size"))
        self.gallery.delegate.show_type_badges = self.store.get_bool("view.type_badges")
        self.gallery.size_changed.connect(lambda s: self.store.set_setting("thumbnail_size", str(s)))
        self.gallery.list.visible_changed.connect(self._on_visible_changed)
        self.gallery.list.selectionModel().currentChanged.connect(self._on_current_changed)
        self.gallery.list.can_drag_groups = lambda: (self.groups_visible and not self.store.read_only
                                                     and not self.gallery.list.group_rows)
        self.gallery.list.header_text = self._group_header_text
        self.gallery.list.header_buttons = self._group_header_buttons
        self.gallery.list.header_action.connect(self.on_group_header_action)
        self.gallery.list.group_of_key = lambda k: self._group_id(k)
        self.gallery.list.group_drop_requested.connect(self.on_group_drop)
        self.gallery.list.can_merge_groups = lambda: self.groups_visible and not self.store.read_only
        self.gallery.list.group_merge_requested.connect(self.on_group_merge_drop)
        self.gallery.list.context_menu_requested.connect(self.show_gallery_menu)
        self.gallery.list.rename_requested.connect(lambda _key: self.start_rename())
        self.gallery.list.open_requested.connect(lambda _key: self.open_loupe())
        self.stack.addWidget(self.gallery)
        self.loupe = LoupeView()
        self.loupe.zoom_changed.connect(self._on_loupe_zoom_changed)
        self.stack.addWidget(self.loupe)
        # Comparison grid (feature 003 US3), context C.
        self.compare = CompareView()
        self.compare.items = self.model.item
        self.compare.mask_for = lambda key: self._mask_image(key)
        self.compare.view_changed.connect(self._on_compare_changed)
        self.compare.grid_changed.connect(self._on_compare_grid)  # feature 017
        self.stack.addWidget(self.compare)
        self._last_zoomed = False
        # Full RAW processing waits until zooming has paused (data-model.md ViewerState).
        self._develop_timer = QTimer(self)
        self._develop_timer.setSingleShot(True)
        self._develop_timer.setInterval(DEVELOP_DELAY_MS)
        self._develop_timer.timeout.connect(self._maybe_develop)
        self.screen_cache: ByteLRU[str, tuple[QImage, bool]] = ByteLRU(
            320 * 1024 * 1024, lambda v: int(v[0].sizeInBytes())
        )
        self.full_cache: OrderedDict[str, tuple[QImage, bool]] = OrderedDict()  # ≤ 3 (research R6)
        self._raw_dev: RawDeveloper | None = None
        self._loupe_row = 0

        # -- information sidebar (the status bar only carries short messages) ----------------
        self.sidebar = Sidebar()
        # Section sizes (dragged separators) survive restarts
        try:
            stored = json.loads(self.store.get_setting("view.sidebar_layout") or "{}")
        except ValueError:
            stored = {}
        self.sidebar.restore_layout(stored if isinstance(stored, dict) else {})
        self.sidebar.sizes_changed.connect(self._save_sidebar_layout)
        # Feature 005: people (a separate database next to the catalog, research F7)
        self.people = PeopleController(self, PeopleStore(self.store.db_path.parent / "people.sqlite3"))
        # Feature 013: the general stores, kept while an anonymous session uses its dataset file
        self.general_store = self.store
        self.general_people = self.people.store
        self.anonymous = False
        self.dataset_path: Path | None = None
        self._pick_override: Callable[[str], Path | None] | None = None  # tests choose paths
        # Reset (delete all LAICA data): tests answer the dialog (typed word, keep models) and
        # replace quitting the app.
        self._reset_override: Callable[[], tuple[str, bool] | None] | None = None
        self._quit: Callable[[], None] = lambda: QApplication.instance().quit()  # type: ignore[union-attr]
        self.reset_result: list[str] = []
        self.people.on_changed = self._refresh_people
        self._consent_override: bool | None = None  # tests answer the consent dialog
        self._last_person_filter: PersonFilter | None = None
        self._pending_person_filter: str | None = None  # the library opened a folder for a person
        self._library_dialog: object | None = None
        self._board_dialog: PeopleBoardDialog | None = None
        self.proxy.persons_of = self._present_of
        # Feature 006: suggested rejects (measurements in the catalog, the section is a view)
        self.rejects = RejectsController(self)
        self.rejects.on_changed = self._refresh_rejects
        # Feature 007: subjects and objects (results in the catalog; feed suggestions and groups)
        self.subjects = SubjectsController(self)
        self.subjects.on_changed = self.on_subjects_changed
        self.model.suggestion_of = self._suggestion_info
        # Feature 010: descriptions (vector + sentence per photo), text search, content names
        self.descriptions = DescriptionsController(self)
        self.duplicates = DuplicatesController(self)  # feature 015: exact duplicates
        self.registry.on_input = self.note_input  # idle → more cores for background work
        self.model_download = ModelDownloadController(self)  # feature 010: missing models
        self.descriptions.on_changed = self.on_descriptions_changed
        self.descriptions.on_search = self.show_search
        self._search_label = ""  # the active search, for the filter item
        self._search_pending = 0
        self.sidebar.description_word.connect(self.text_search)
        self._mask_cache: OrderedDict[str, QImage] = OrderedDict()
        # Folder-wide information and background work in the status bar (change request)
        self.status = StatusPanel(self, lambda aid: self.registry.action(aid).shortcut_label())
        self.statusBar().addPermanentWidget(self.status)
        # Feature 008: the view (with the thumbnail size slider) and the filters live in the status bar
        self.status.attach_size_slider(self.gallery.size_slider)
        self.status.filter_clicked.connect(self.on_filter_chip)
        self.gallery.size_shown.connect(lambda _size: self.update_sidebar_view())
        self.tasks = TaskTracker({
            "Reading photo details": lambda: len(self._pending_meta),
            "Checking for duplicates": lambda: self.duplicates.pending_count(),  # feature 017: first
            "Grouping similar photos": lambda: len(self._desc_pending),
            "Measuring panoramas": lambda: len(self._pano_pending),
            "Finding faces": lambda: len(self.people._pending),  # noqa: SLF001
            "Recognising subjects and objects": lambda: len(self.subjects._pending),  # noqa: SLF001
            "Checking sharpness and exposure": lambda: len(self.rejects._pending),  # noqa: SLF001
            "Checking faces for focus": lambda: len(self.rejects._focus_pending),  # noqa: SLF001
            "Checking subjects for focus": lambda: len(self.subjects._focus_pending),  # noqa: SLF001
            "Describing photos": self.descriptions.pending_count,
            "Downloading description models (MB)": lambda: self.model_download.remaining_mb(),
        }, waiting={
            "Reading photo details": lambda: self._analysis_open() and not self.metadata_settled,
            "Grouping similar photos": lambda: self._analysis_open() and bool(self.descriptors_missing()),
            "Finding faces": self._faces_waiting,
            "Recognising subjects and objects": self._subjects_waiting,
            "Checking sharpness and exposure": self._quality_waiting,
            "Describing photos": self._descriptions_waiting,
        }, totals={
            "Reading photo details": lambda: sum(1 for it in self.model.items if not it.missing),
        })
        self._task_timer = QTimer(self)
        self._task_timer.setInterval(300)
        self._task_timer.timeout.connect(self._update_tasks)
        self._task_timer.start()
        self._histogram_key: tuple[str, int] | None = None
        self._histogram: Any = None
        self._mask_pending: set[str] = set()
        self.model.people_of = self._people_badge
        self.sidebar.people.row_activated.connect(lambda key: self.filter_by_person(key))
        self.sidebar.people.menu_requested.connect(lambda _key, pos: self.show_people_menu(pos))
        self.sidebar.people.list.merge_dropped.connect(self.merge_people)
        self.loupe.faces_for = self._face_frames
        # Feature 006: suggestion line, "Show why", sharpness mask
        self.loupe.suggestion_for = self._loupe_suggestion
        self.loupe.details_for = lambda key: self._suggestion_details(key)
        self.loupe.subjects_for = lambda key: self.subjects.info(key)
        self.loupe.subject_detail_for = self._subject_detail
        self.loupe.mask_for = self._mask_image
        self.loupe.mask_note = self._mask_note
        self.loupe.show_mask = self.compare.show_mask = self.store.get_bool("view.sharpness_mask")
        self.loupe.face_clicked.connect(self._face_menu)
        self.gallery.list.rename_committed.connect(self.finish_rename)
        self.gallery.list.rename_cancelled.connect(self.focus_main_view)
        self._renaming: str | None = None  # id of the group whose name is being edited
        body.addWidget(self.sidebar)
        self.stack.currentChanged.connect(lambda _page: self.update_sidebar_view())
        # In the gallery, exposure data for the selected photo is read once navigation pauses.
        self._exposure_timer = QTimer(self)
        self._exposure_timer.setSingleShot(True)
        self._exposure_timer.setInterval(EXPOSURE_DELAY_MS)
        self._exposure_timer.timeout.connect(self._request_selected_exposure)

        self.overlay = ShortcutOverlay(registry, central)
        self.toast = Toast(self.stack)
        self.key_hints = KeyHints(registry, self.stack)
        self.stack.currentChanged.connect(lambda _page: self.update_key_hints())
        self.watcher = FolderWatcher()
        self.watcher.changed.connect(self._rescan)
        self.watcher.availability_changed.connect(self._on_availability_changed)
        self._unavailable_banner: InfoBanner | None = None

        # Metadata is written in batches (one transaction per flush), not one commit per item.
        self._meta_buffer: list[tuple[str, ItemMetadata, Fingerprint | None, int | None]] = []
        self._meta_flush = QTimer(self)
        self._meta_flush.setSingleShot(True)
        self._meta_flush.setInterval(150)
        self._meta_flush.timeout.connect(self.flush_metadata)

        self._desc_defer_timer = QTimer(self)
        self._desc_defer_timer.setSingleShot(True)
        self._desc_defer_timer.setInterval(DESC_DEFER_MS)
        self._desc_defer_timer.timeout.connect(self._resume_analysis)
        self._regroup_timer = QTimer(self)
        self._regroup_timer.setSingleShot(True)
        self._regroup_timer.setInterval(REGROUP_DELAY_MS)
        self._regroup_timer.timeout.connect(self._resegment)

        self._save_view_timer = QTimer(self)
        self._save_view_timer.setSingleShot(True)
        self._save_view_timer.setInterval(500)
        self._save_view_timer.timeout.connect(self._save_view_state)

        self.menus: dict[str, QMenu] = {}
        self._menu_actions: list[tuple[str, QAction]] = []
        for name in ("&File", "&Edit", "&View", "&Cull", "&Group", "&Stack", "&People", "&Help"):
            self.menus[name.replace("&", "")] = self.menuBar().addMenu(name)
        self._register_actions()
        self._load_custom_shortcuts()
        self.registry.bindings_changed.connect(self._on_bindings_changed)
        self.registry.attach(self)
        self.set_empty_message(self.welcome_text())
        self._was_maximized = False
        self.set_chrome_hidden(self.store.get_bool("view.chrome_hidden"))
        self.set_sidebar_visible(self.sidebar_on)
        if self.store.get_bool("view.group_gallery"):
            self.model.group_rows = True
            self.gallery.list.set_group_rows(True)
        self.update_key_hints()
        self._shortcut_reference: ShortcutReference | None = None
        self.stack.currentChanged.connect(lambda _i: self._refresh_reference())

        if self.store.read_only:
            self.show_banner(
                "The session database was written by a newer LAICA version. It is opened read-only "
                "and your decisions in this window will not be saved."
            )

    # -- actions -------------------------------------------------------------------------

    def _register_actions(self) -> None:
        r = self.registry
        r.register("help.shortcuts", "Show shortcut sheet", ["Question", "F1"], ALL_CONTEXTS,
                   self.overlay.toggle, group="Help", global_=True)
        r.register("help.reference", "Keyboard Shortcuts", ["Mod+Slash"], ALL_CONTEXTS,
                   self.open_shortcut_reference, group="Help", global_=True)
        r.register("help.quick_start", "Quick Start", ["Shift+F1"], ALL_CONTEXTS,
                   self.open_quick_start, group="Help", global_=True)
        r.register("help.about", "About LAICA", [], [], self.open_about, group="Help")
        r.register("file.open", "Open folder…", ["Mod+O"], [G, L], self.choose_folder, group="File")
        r.register("file.open_recent", "Open recent folder…", ["Mod+Shift+O"], [G, L], self.popup_recent,
                   group="File")
        # Feature 013 (specs/013-anonymous-mode/contracts/keyboard-shortcuts.md)
        r.register("file.open_anonymous", "Open folder anonymously…", ["Mod+Alt+O"], [G, L],
                   self.open_anonymous_folder, group="File")
        # Feature 016: more folders in one session
        r.register("file.add_folder", "Add folder to this session…", ["Mod+Alt+A"], [G, L],
                   self.add_folder_to_session, group="File")
        r.register("file.remove_folder", "Remove added folder…", ["Mod+Alt+Shift+A"], [G, L],
                   self.remove_folder_from_session, group="File")
        r.register("file.open_dataset", "Open anonymous dataset…", ["Mod+Alt+Shift+O"], [G, L],
                   lambda: self.open_anonymous_dataset(), group="File")
        r.register("file.delete_dataset", "Delete this anonymous dataset…", ["Mod+Alt+Shift+Delete"], [G, L],
                   self.delete_anonymous_dataset, group="File")
        r.register("app.delete_all_data", "Delete all LAICA data…", ["Mod+Alt+Shift+R"], [G, L],
                   self.delete_all_data, group="File")
        r.register("file.reveal", reveal.reveal_label(), ["Mod+Shift+F"], [G, L], self.reveal_current,
                   group="File")
        r.register("file.copy_path", "Copy file path", ["Mod+Shift+C"], [G, L], self.copy_current_path,
                   group="File")
        # Native gallery navigation (handled by the list view itself; listed for the overview).
        r.register("nav.next_prev", "Next / previous item", ["Right", "Left"], [G], group="Navigate")
        r.register("nav.rows", "Row down / up", ["Down", "Up"], [G], group="Navigate")
        r.register("nav.first_last", "First / last item", ["Home", "End"], [G], group="Navigate")
        r.register("nav.pages", "Page down / up", ["PageDown", "PageUp"], [G], group="Navigate")
        r.register("nav.extend", "Extend selection", ["Shift+Right", "Shift+Left", "Shift+Down", "Shift+Up"],
                   [G], group="Navigate")
        r.register("nav.select_all", "Select all (filtered)", ["Mod+A"], [G], group="Navigate")
        r.register("view.smaller", "Thumbnails smaller", ["Minus"], [G],
                   lambda: self.gallery.step_size(-1), group="View")
        r.register("view.larger", "Thumbnails larger", ["Plus"], [G],
                   lambda: self.gallery.step_size(+1), group="View")
        r.register("view.sort_time", "Sort by capture time", [], [G, L],
                   lambda: self.set_sort_order(SortOrder.CAPTURE_TIME), group="View")
        r.register("view.sort_name", "Sort by file name", [], [G, L],
                   lambda: self.set_sort_order(SortOrder.FILE_NAME), group="View")
        # Feature 015 (specs/015-duplicates-and-folders/contracts/keyboard-shortcuts.md)
        r.register("view.folder_sections", "Separate folders (on / off)", ["Mod+Shift+E"], [G, L],
                   self.toggle_folder_sections, group="View")

        # Decisions (US2)
        r.register("cull.keep", "Keep", ["P"], [G, L], lambda: self.set_mark(Mark.KEEP), group="Cull")
        r.register("cull.reject", "Reject (no file is changed)", ["X"], [G, L],
                   lambda: self.set_mark(Mark.REJECT), group="Cull")
        r.register("cull.clear", "Clear mark", ["U"], [G, L], lambda: self.set_mark(Mark.NONE), group="Cull")
        r.register("cull.auto_advance", "Toggle auto-advance", ["A"], [G, L], self.toggle_auto_advance,
                   group="Cull")
        r.register("nav.next_unmarked", "Next unmarked photo", ["N"], [G, L],
                   lambda: self.jump_unmarked(+1), group="Navigate")
        r.register("nav.prev_unmarked", "Previous unmarked photo", ["Shift+N"], [G, L],
                   lambda: self.jump_unmarked(-1), group="Navigate")
        # Ratings and filters (US4)
        for n in range(1, 6):
            r.register(f"rate.{n}", f"Rate {n} star{'s' if n > 1 else ''}", [str(n)], [G, L],
                       partial(self.set_rating, n), group="Rate")
        r.register("rate.0", "Clear rating", ["0"], [G, L], lambda: self.set_rating(0), group="Rate")
        for key, title, mark in (("0", "all", None), ("1", "kept", Mark.KEEP), ("2", "rejected", Mark.REJECT),
                                 ("3", "unmarked", Mark.NONE)):
            r.register(f"filter.mark_{title}", f"Show {title}", [f"Mod+{key}"], [G, L],
                       partial(self.set_mark_filter, mark), group="Filter")
        for n in range(1, 6):
            r.register(f"filter.min_{n}", f"Show ≥ {n} star{'s' if n > 1 else ''}", [f"Shift+{n}"], [G, L],
                       partial(self.set_min_rating, n), group="Filter")
        r.register("filter.min_0", "Clear rating filter", ["Shift+0"], [G, L], lambda: self.set_min_rating(0),
                   group="Filter")
        r.register("filter.unrated", "Show unrated", ["Mod+4"], [G, L], lambda: self.set_unrated_only(True),
                   group="Filter")
        for n, (name, title) in enumerate(TYPE_FILTERS.items(), start=5):
            r.register(f"filter.{name}", f"Show {title.lower()}", [f"Mod+{n}"], [G, L],
                       partial(self.set_type_filter, name), group="Filter")
        r.register("stack.next", "Next stack", ["Alt+Shift+Down"], [G, L], lambda: self.jump_stack(+1),
                   group="Stack")
        r.register("stack.prev", "Previous stack", ["Alt+Shift+Up"], [G, L], lambda: self.jump_stack(-1),
                   group="Stack")
        r.register("filter.clear", "Clear all filters (else close the open stack)", ["Escape"], [G],
                   self.clear_filters, group="Filter",
                   enabled=lambda: self.proxy.active or self._open_stack_here() is not None)
        redo_keys = ["Mod+Shift+Z"] if IS_MAC else ["Mod+Shift+Z", "Mod+Y"]
        r.register("edit.undo", "Undo", ["Mod+Z"], [G, L, C, "F", "S"], self.undo, group="Edit",
                   enabled=lambda: self.history is not None and self.history.can_undo)
        r.register("edit.redo", "Redo", redo_keys, [G, L, C, "F", "S"], self.redo, group="Edit",
                   enabled=lambda: self.history is not None and self.history.can_redo)
        r.register("restore.apply", "Restore earlier marks", ["Mod+R"], [G, L, R], self.restore_earlier,
                   group="Restore", enabled=self._banner_shown)
        r.register("restore.fresh", "Start fresh (don't ask again)", ["Mod+Shift+R"], [G, L, R],
                   self.restore_decline, group="Restore", enabled=self._banner_shown)
        r.register("restore.dismiss", "Dismiss banner (ask next time)", ["Escape"], [R],
                   self.restore_dismiss, group="Restore", enabled=self._banner_shown)

        # Finish (feature 009): export + Trash in one overview; actions in context F are routed to it.
        r.register("file.export", "Finish: export kept photos…", ["Mod+E"], [G, L], self.open_export, group="File")
        r.register("cull.finalize", "Finish: export kept, trash rejected…", ["Mod+Enter"], [G, L],
                   self.open_finalize, group="Cull")
        r.register("cull.finish_group", "Finish this group…", ["Mod+Shift+Enter"], [G, L, C], self.finish_group,
                   group="Group")
        fin = partial(partial, self._finish_call)  # fin(name) → a callable running self._finish_call(name)
        r.register("finalize.rows", "Move between rows", ["Down", "Up"], ["F"], group="Finish")
        r.register("finalize.toggle", "Tick / untick file (photo row: all its images)", ["Space"], ["F"],
                   fin("toggle_current"), group="Finish")
        r.register("finalize.take_out", "Take photo out of the Trash part", ["U", "Delete", "Backspace"], ["F"],
                   fin("take_out_current"), group="Finish")
        r.register("finalize.confirm", "Finish (when confirmed)", ["Mod+Enter"], ["F"], fin("confirm"), group="Finish")
        r.register("finalize.review_suggestions", "Review open suggestions", ["R"], ["F"],
                   fin("review_suggestions"), group="Finish")
        r.register("finalize.cancel", "Cancel (no change on disk)", ["Escape"], ["F"], fin("cancel"), group="Finish")
        r.register("finish.export_toggle", "Export part on / off", ["Alt+E"], ["F"], fin("toggle_export"),
                   group="Finish")
        r.register("finish.trash_toggle", "Trash part on / off", ["Alt+T"], ["F"], fin("toggle_trash"),
                   group="Finish")
        r.register("finish.prefix_toggle", "Date and number names on / off", ["Alt+N"], ["F"], fin("toggle_prefix"),
                   group="Finish")
        r.register("finish.flat_toggle", "All into one folder on / off", ["Alt+F"], ["F"], fin("toggle_flat"),
                   group="Finish")  # feature 017
        r.register("finish.choose_target", "Choose export folder…", ["Mod+O"], ["F"], fin("choose_target"),
                   group="Finish")
        r.register("finish.rename", "Rename the selected folder (and group)", ["F2"], ["F"], fin("rename_current"),
                   group="Finish")
        r.register("finish.show_unmarked", "Show unmarked photos instead", ["Mod+U"], ["F"], fin("show_unmarked"),
                   group="Finish")

        # Large view (US3)
        r.register("loupe.toggle", "Large view on / off", ["Enter", "Space"], [G, L], self.toggle_loupe,
                   group="Large view")
        r.register("loupe.leave", "Back to gallery", ["Escape"], [L], self.close_loupe, group="Large view")
        r.register("loupe.next", "Next item (zoom is kept)", ["Right"], [L], lambda: self.loupe_step(+1),
                   group="Large view")
        r.register("loupe.prev", "Previous item", ["Left"], [L], lambda: self.loupe_step(-1), group="Large view")
        r.register("loupe.first", "First item", ["Home"], [L], lambda: self.loupe_jump(0), group="Large view")
        r.register("loupe.last", "Last item", ["End"], [L], lambda: self.loupe_jump(-1), group="Large view")
        r.register("zoom.toggle", "Zoom: fit ↔ 100% (at pointer)", ["Z"], [L], self.zoom_toggle, group="Zoom")
        r.register("zoom.in", "Zoom in one step (50 / 75 / 100 / 200%)", ["Plus"], [L], lambda: self.zoom_step(+1),
                   group="Zoom")
        r.register("zoom.out", "Zoom out one step", ["Minus"], [L], lambda: self.zoom_step(-1), group="Zoom")
        for name, key, dx, dy in (("left", "Left", -1, 0), ("right", "Right", 1, 0), ("up", "Up", 0, -1),
                                  ("down", "Down", 0, 1)):
            r.register(f"zoom.pan_{name}", f"Pan {name} (or drag)", [f"Shift+{key}"], [L],
                       partial(self.loupe.pan, 0.1 * dx, 0.1 * dy), group="Zoom")
        r.register("settings.open", "Settings…", ["Mod+Comma"], [G, L], self.open_settings, group="Edit")
        r.register("settings.reset", "Reset all settings and shortcuts to defaults…", [], [G, L],
                   self.reset_all_settings, group="Edit")
        r.register("file.reset_folder", "Clear culling progress for this folder…", ["Mod+Shift+Backspace"], [G, L],
                   self.reset_folder, group="File")
        r.register("view.fullscreen", "Full screen on / off", ["F", "Meta+Mod+F" if IS_MAC else "F11"], [G, L, C],
                   self.toggle_fullscreen, group="View")
        r.register("view.chrome", "Hide / show menu and status bar" if not IS_MAC else "Hide / show status bar",
                   ["Tab"], [G, L, C], self.toggle_chrome, group="View")
        r.register("view.sidebar", "Sidebar (photo information) on / off", ["I"], [G, L, C], self.toggle_sidebar,
                   group="View")
        # Photo groups (feature 003, contracts/keyboard-shortcuts.md)
        r.register("view.group_gallery", "Group gallery (a row per group) on / off", ["G"], [G, L],
                   self.toggle_group_gallery, group="View")
        r.register("view.groups", "Group bands in the gallery on / off", ["Shift+G"], [G, L], self.toggle_groups,
                   group="View")
        r.register("view.key_hints", "Key hints on / off", ["H"], [G, L, C], self.toggle_key_hints, group="View")
        # Image types and stacks (feature 004, contracts/keyboard-shortcuts.md)
        r.register("view.type_badges", "Type badges on / off", [], [G, L], self.toggle_type_badges, group="View")
        r.register("stack.toggle", "Open / close stack", ["E"], [G], self.toggle_stack, group="Stack")
        r.register("stack.cover", "Make this frame the cover", ["Shift+E"], [G, L], self.set_stack_cover,
                   group="Stack")
        r.register("stack.make", "Stack the selected photos", ["T"], [G], self.make_stack, group="Stack")
        r.register("stack.take_out", "Take out of stack", ["Shift+O"], [G], self.take_out_of_stack, group="Stack")
        r.register("stack.confirm", "Confirm suggested stack", ["Shift+K"], [G, L], self.confirm_stack,
                   group="Stack")
        r.register("stack.dissolve", "Dissolve stack", ["Shift+U"], [G, L], self.dissolve_stack, group="Stack")
        # People (feature 005, contracts/keyboard-shortcuts.md)
        r.register("people.focus", "Go to the People list", ["Shift+P"], [G, L], self.focus_people, group="People")
        r.register("people.filter_this", "Show this person's photos", ["Enter"], [P],
                   lambda: self.filter_by_person(), group="People")
        r.register("people.filter_add_all", "Add person: together", ["Shift+Enter"], [P],
                   lambda: self.filter_by_person(mode=FilterMode.ALL), group="People")
        r.register("people.filter_add_any", "Add person: either", ["Alt+Enter"], [P],
                   lambda: self.filter_by_person(mode=FilterMode.ANY), group="People")
        r.register("people.name", "Name person…", ["F2"], [P], self.name_person, group="People")
        r.register("people.merge_next", "Merge with the next person", ["M"], [P], self.merge_person_next,
                   group="People")
        r.register("people.merge_selected", "Merge the selected people into one", ["Shift+M"], [P],
                   self.merge_selected_people, group="People")
        r.register("people.ignore", "Ignore these faces", ["Delete", "Backspace"], [P], self.ignore_person_row,
                   group="People")
        r.register("people.leave", "Back to the photos", ["Escape"], [P], self.leave_people, group="People")
        r.register("people.find", "Find person, object or description…", ["Mod+F"], [G, L], self.find_person,
                   group="People")
        # Feature 010: describing photos (contracts/keyboard-shortcuts.md)
        r.register("describe.download", "Download description models…", [], [G, L],
                   lambda: self.offer_model_download(), group="View")
        r.register("describe.similar", "Similar photos", ["Alt+S"], [G, L], self.similar_photos, group="View")
        r.register("describe.search_caption", "Search for this photo's description", ["Alt+D"], [G, L],
                   self.search_caption, group="View")
        r.register("people.filter_toggle", "Person / object filter on / off", ["Mod+9"], [G, L], self.toggle_person_filter,
                   group="People")
        r.register("people.confirm", "Confirm the suggested names in this photo", ["Y"], [G, L],
                   self.confirm_people_here, group="People")
        r.register("people.confirm_person", "Confirm all suggestions of this person", ["Shift+Y"], [G, L, P],
                   self.confirm_person_all, group="People")
        r.register("people.reject", "Not this person", [], [G, L, P], self.reject_people_here, group="People")
        r.register("people.frames", "Frames on / off (faces, subjects, objects)", ["Shift+F"], [L], self.toggle_face_frames,
                   group="People")
        r.register("people.library", "Person library…", ["Mod+Shift+P"], [G, L], self.open_person_library,
                   group="People")
        r.register("people.clear_folder", "Clear face data of this folder…", [], [G], self.clear_folder_faces,
                   group="People")
        r.register("view.faces_enabled", "Face recognition on / off", [], [G, L], self.toggle_faces_enabled,
                   group="People")
        # Feature 007 (specs/007-object-recognition/contracts/keyboard-shortcuts.md)
        r.register("view.subjects_enabled", "Subject and object recognition on / off", [], [G, L],
                   self.toggle_subjects_enabled, group="View")
        r.register("people.board", "People of this folder…", ["Mod+Shift+M"], [G, L, P], self.open_people_board,
                   group="People")
        # Feature 006 (specs/006-reject-suggestions/contracts/keyboard-shortcuts.md)
        r.register("rejects.jump", "Go to “Suggested to remove”", ["Shift+R"], [G, L], self.jump_to_suggestions,
                   group="Suggestions")
        r.register("rejects.next", "Next suggestion", ["B"], [G, L], lambda: self.step_suggestion(+1),
                   group="Suggestions")
        r.register("rejects.prev", "Previous suggestion", ["Shift+B"], [G, L], lambda: self.step_suggestion(-1),
                   group="Suggestions")
        r.register("rejects.reject_all", "Reject all suggested", ["Mod+Shift+B"], [G, L], self.reject_all_suggested,
                   group="Suggestions")
        r.register("rejects.dismiss", "Not a reject", ["D"], [G, L], self.dismiss_suggestions, group="Suggestions")
        r.register("rejects.details", "Show why", ["Shift+D"], [L], self.toggle_suggestion_details,
                   group="Suggestions")
        r.register("rejects.group_duplicates", "Suggest weaker duplicates in this group on / off", ["Mod+Shift+D"],
                   [G, L], lambda: self.toggle_group_duplicates(), group="Suggestions")
        r.register("rejects.group_reject_marked", "Reject marked duplicates of this group", ["Alt+Shift+X"], [G, L],
                   lambda: self.reject_group_duplicates(), group="Suggestions")
        r.register("filter.suggested", "Filter: suggested to remove", ["Alt+B"], [G, L], self.toggle_suggested_filter,
                   group="Suggestions")
        r.register("status.view", "View details", ["Mod+Shift+V"], [G, L], lambda: self.status.show_view(),
                   group="View")
        r.register("status.filters", "Filter details", ["Mod+Shift+K"], [G, L], lambda: self.status.show_filters(),
                   group="View")
        r.register("status.folder", "Folder details", ["Mod+Shift+L"], [G, L], lambda: self.status.show_folder(),
                   group="View")
        r.register("status.anonymous", "Anonymous session details", ["Mod+Shift+Y"], [G, L],
                   lambda: self.status.show_anonymous(), group="View")
        r.register("status.progress", "Culling progress details", ["Mod+Shift+I"], [G, L],
                   lambda: self.status.show_progress(), group="View")
        r.register("status.tasks", "Background work details", ["Mod+Shift+J"], [G, L],
                   lambda: self.status.show_tasks(), group="View")
        r.register("view.sharpness_mask", "Sharpness mask on / off", ["Shift+S"], [L, C], self.toggle_sharpness_mask,
                   group="View")
        # Feature 017: rotate (contracts/keyboard-shortcuts.md)
        r.register("edit.rotate_right", "Rotate 90° clockwise", ["Mod+Alt+Right"], [G, L],
                   lambda: self.rotate_photos(+1), group="Edit photo")
        r.register("edit.rotate_left", "Rotate 90° counter-clockwise", ["Mod+Alt+Left"], [G, L],
                   lambda: self.rotate_photos(-1), group="Edit photo")
        r.register("edit.crop", "Crop…", ["R"], [G, L], self.start_crop, group="Edit photo")
        r.register("crop.apply", "Apply the crop", ["Enter"], [K], self.crop_apply, group="Crop tool")
        r.register("crop.cancel", "Leave without changes", ["Escape"], [K], self.crop_cancel, group="Crop tool")
        r.register("crop.reset", "Remove the crop (whole photo)", ["Backspace", "Delete"], [K], self.crop_reset,
                   group="Crop tool")
        r.register("crop.aspect", "Next aspect ratio", ["A"], [K], self.crop_aspect, group="Crop tool")
        r.register("crop.orientation", "Portrait ↔ landscape", ["O"], [K], self.crop_orientation, group="Crop tool")
        r.register("crop.move", "Move the frame (Shift: 10×)",
                   ["Left", "Right", "Up", "Down", "Shift+Left", "Shift+Right", "Shift+Up", "Shift+Down"], [K],
                   self.crop_move, group="Crop tool")
        r.register("crop.resize", "Resize the frame (Shift: 10×)",
                   ["Alt+Left", "Alt+Right", "Alt+Up", "Alt+Down", "Alt+Shift+Left", "Alt+Shift+Right",
                    "Alt+Shift+Up", "Alt+Shift+Down"], [K], self.crop_resize, group="Crop tool")
        r.register("crop.rotate_right", "Rotate 90° clockwise", ["Mod+Alt+Right"], [K],
                   lambda: self.crop_rotate(+1), group="Crop tool")
        r.register("crop.rotate_left", "Rotate 90° counter-clockwise", ["Mod+Alt+Left"], [K],
                   lambda: self.crop_rotate(-1), group="Crop tool")
        board = partial(partial, self._board_call)  # board(name) → a callable running self._board_call(name)
        r.register("board.merge", "Merge the selected tiles into one person", ["M"], ["S"], board("merge_selected"),
                   group="Sort people")
        r.register("board.name", "Name person…", ["F2"], ["S"], board("name_current"), group="Sort people")
        r.register("board.similar", "Look-alikes of this one first", ["S"], ["S"], board("similar_first"),
                   group="Sort people")
        r.register("board.reorder", "Look-alikes side by side", ["O"], ["S"], board("reorder"), group="Sort people")
        r.register("board.singles", "Single faces on / off", ["Shift+S"], ["S"], board("toggle_singles"),
                   group="Sort people")
        r.register("people.window_scope", "Switch: this folder / all folders", ["V"], ["S", B],
                   board("switch_scope"), group="People window")
        r.register("people.all_faces", "All faces of this person…", ["Space"], ["S", B], board("show_all_faces"),
                   group="People window")
        r.register("people.move_faces", "Move the selected faces to another person…", ["A"], ["S", B],
                   board("move_faces"), group="People window")
        r.register("board.ignore", "Forget / ignore these faces", ["Delete", "Backspace"], ["S"],
                   board("ignore_current"), group="Sort people")
        lib = partial(partial, self._library_call)  # lib(name) → a callable running self._library_call(name)
        r.register("library.rename", "Rename person", ["F2"], [B], lib("rename_current"), group="Person library")
        r.register("library.data", "Show stored data of this person", ["I"], [B], lib("show_data"),
                   group="Person library")
        r.register("library.merge", "Merge selected persons", ["M"], [B], lib("merge_selected"),
                   group="Person library")
        r.register("library.delete", "Delete person…", ["Delete", "Backspace"], [B], lib("delete_current"),
                   group="Person library")
        r.register("library.open_folder", "Open folder filtered to this person", ["Enter"], [B],
                   lib("open_current_folder"), group="Person library")
        r.register("library.clear_all", "Clear all people data…", ["Mod+Shift+Delete"], [B], lib("clear_all"),
                   group="Person library")
        r.register("group.reject_rest", "Reject the group's unmarked photos", ["Shift+X"], [G, L],
                   lambda: self.reject_group(unmarked_only=True), group="Group")
        r.register("group.reject_all", "Reject the whole group", ["Mod+Shift+X"], [G, L],
                   lambda: self.reject_group(unmarked_only=False), group="Group")
        r.register("group.next", "Next group", ["Alt+Down"], [G, L], lambda: self.group_step(+1),
                   group="Group")
        # Feature 012 (specs/012-subfolders/contracts/keyboard-shortcuts.md)
        r.register("folder.next", "Next folder", ["Mod+Alt+Down"], [G, L], lambda: self.folder_step(+1),
                   group="Navigate")
        r.register("folder.prev", "Previous folder", ["Mod+Alt+Up"], [G, L], lambda: self.folder_step(-1),
                   group="Navigate")
        r.register("group.prev", "Previous group", ["Alt+Up"], [G, L], lambda: self.group_step(-1),
                   group="Group")
        r.register("group.merge_next", "Merge with next group", ["M"], [G], lambda: self.merge_group(+1),
                   group="Group")
        r.register("group.merge_prev", "Merge with previous group", ["Shift+M"], [G],
                   lambda: self.merge_group(-1), group="Group")
        r.register("group.split", "Split group before this photo", ["S"], [G], self.split_group, group="Group")
        r.register("group.merge_selected", "Merge the groups of the selected photos", ["J"], [G],
                   self.merge_selected_groups, group="Group")
        r.register("group.new_from_selection", "New group from the selected photos", ["Shift+J"], [G],
                   self.group_from_selection, group="Group")
        r.register("group.move_next", "Move selected photos to next group", ["Alt+Right"], [G],
                   lambda: self.move_to_group(+1), group="Group")
        r.register("group.move_prev", "Move selected photos to previous group", ["Alt+Left"], [G],
                   lambda: self.move_to_group(-1), group="Group")
        r.register("group.regroup", "Regroup folder automatically…", ["Mod+Shift+G"], [G], self.regroup,
                   group="Group")
        r.register("group.rename", "Rename group…", ["F2"], [G, L], self.start_rename, group="Group")
        # Comparison (US3, context C)
        r.register("compare.open", "Compare group…", ["C"], [G, L], self.open_compare, group="Group")
        for name, key, dx, dy in (("left", "Left", -1, 0), ("right", "Right", 1, 0), ("up", "Up", 0, -1),
                                  ("down", "Down", 0, 1)):
            r.register(f"compare.focus_{name}", f"Focus the photo {name}", [key], [C],
                       partial(self._compare_focus, dx, dy), group="Comparison")
        r.register("compare.page_next", "Next four photos", ["PageDown"], [C], lambda: self.compare.slide(+1),
                   group="Comparison")
        r.register("compare.page_prev", "Previous four photos", ["PageUp"], [C], lambda: self.compare.slide(-1),
                   group="Comparison")
        r.register("compare.first", "First photos", ["Home"], [C],
                   lambda: self._compare_do(lambda s: s.home_end(False)), group="Comparison")
        r.register("compare.last", "Last photos", ["End"], [C],
                   lambda: self._compare_do(lambda s: s.home_end(True)), group="Comparison")
        r.register("compare.remove", "Remove photo (reject)", ["X", "Delete", "Backspace"], [C],
                   self.compare_remove, group="Comparison")
        r.register("compare.keep", "Keep", ["P"], [C], lambda: self._compare_mark(Mark.KEEP), group="Comparison")
        r.register("compare.clear", "Clear mark", ["U"], [C], lambda: self._compare_mark(Mark.NONE),
                   group="Comparison")
        for n in range(0, 6):
            r.register(f"compare.rate_{n}", f"Rate {n} star{'s' if n != 1 else ''}" if n else "Clear rating",
                       [str(n)], [C], partial(self._compare_rate, n), group="Comparison")
            r.register(f"compare.threshold_{n}", f"Compare photos with ≥ {n}★" if n else "Compare all photos",
                       [f"Shift+{n}"], [C], partial(self.compare_threshold, n), group="Comparison")
        r.register("compare.zoom_toggle", "Zoom: fit ↔ 100%", ["Z"], [C],
                   lambda: self.compare.toggle_zoom(self._compare_pointer()), group="Comparison")
        r.register("compare.zoom_in", "Zoom in", ["Plus"], [C], lambda: self.compare.step_zoom(+1),
                   group="Comparison")
        r.register("compare.zoom_out", "Zoom out", ["Minus"], [C], lambda: self.compare.step_zoom(-1),
                   group="Comparison")
        r.register("compare.link_zoom", "Link zoom on / off (all photos together)", ["L"], [C],
                   self.toggle_link_zoom, group="Comparison")  # feature 009
        r.register("compare.grid_larger", "More photos per page", ["Alt+Plus"], [C], lambda: self.compare_grid(+1),
                   group="Comparison")  # feature 017
        r.register("compare.grid_smaller", "Fewer photos per page", ["Alt+Minus"], [C],
                   lambda: self.compare_grid(-1), group="Comparison")
        r.register("compare.finish", "Done: keep the remaining photos", ["Enter"], [C], self.compare_finish,
                   group="Comparison")
        r.register("compare.close", "Leave comparison (no further mark)", ["Escape"], [C], self.close_compare,
                   group="Comparison")

        self.add_menu_action("File", "file.open")
        self.add_menu_action("File", "file.open_anonymous")
        self.add_menu_action("File", "file.add_folder")
        self.add_menu_action("File", "file.remove_folder")
        self.add_menu_action("File", "file.open_dataset")
        self.add_menu_action("File", "file.delete_dataset")
        self.recent_menu = self.menus["File"].addMenu("Open Recent")
        self.recent_menu.setToolTipsVisible(True)
        self.recent_menu.aboutToShow.connect(self._build_recent_menu)
        self.menus["File"].addSeparator()
        self.add_menu_action("File", "file.export")
        self.add_menu_action("File", "file.reset_folder")
        self.add_menu_action("File", "app.delete_all_data")
        self.menus["File"].addSeparator()
        self.add_menu_action("File", "file.reveal")
        self.add_menu_action("File", "file.copy_path")
        self.add_menu_action("View", "loupe.toggle")
        self.add_menu_action("View", "zoom.toggle")
        self.add_menu_action("View", "view.sidebar")
        self.add_menu_action("View", "view.group_gallery")
        self.add_menu_action("View", "view.groups")
        self.add_menu_action("View", "view.key_hints")
        self.add_menu_action("View", "view.sharpness_mask")
        self.add_menu_action("View", "view.subjects_enabled")
        self.add_menu_action("View", "describe.similar")
        self.add_menu_action("View", "describe.search_caption")
        self.add_menu_action("View", "describe.download")
        self.add_menu_action("View", "view.type_badges")
        self.menus["View"].addSeparator()
        self.add_menu_action("Group", "group.next")
        self.add_menu_action("Group", "group.prev")
        self.menus["Group"].addSeparator()
        for aid in ("group.merge_next", "group.merge_prev", "group.merge_selected", "group.new_from_selection",
                    "group.split", "group.move_next", "group.move_prev"):
            self.add_menu_action("Group", aid)
        self.menus["Group"].addSeparator()
        self.add_menu_action("Group", "group.reject_rest")
        self.add_menu_action("Group", "group.reject_all")
        self.add_menu_action("Group", "group.rename")
        for aid in ("stack.next", "stack.prev", "stack.toggle", "stack.cover", "stack.make", "stack.take_out",
                    "stack.confirm", "stack.dissolve"):
            self.add_menu_action("Stack", aid)
        for aid in ("people.find", "people.filter_toggle", "people.focus", "people.confirm", "people.confirm_person",
                    "people.reject", "people.frames", "people.board", "people.library", "people.clear_folder",
                    "view.faces_enabled"):
            self.add_menu_action("People", aid)
        self.add_menu_action("Group", "compare.open")
        self.add_menu_action("Group", "compare.link_zoom")
        self.add_menu_action("Group", "cull.finish_group")
        self.menus["Group"].addSeparator()
        self.add_menu_action("Group", "group.regroup")
        self.add_menu_action("Edit", "edit.undo")
        self.add_menu_action("Edit", "edit.redo")
        self.menus["Edit"].addSeparator()
        self.add_menu_action("Edit", "edit.crop")
        self.add_menu_action("Edit", "edit.rotate_right")
        self.add_menu_action("Edit", "edit.rotate_left")
        self.menus["Edit"].addSeparator()
        self.add_menu_action("Edit", "settings.open")
        self.add_menu_action("Edit", "settings.reset")
        self.add_menu_action("Cull", "cull.keep")
        self.add_menu_action("Cull", "cull.reject")
        self.add_menu_action("Cull", "cull.clear")
        self.menus["Cull"].addSeparator()
        suggestions = self.menus["Cull"].addMenu("Suggestions")  # feature 006
        for aid in ("rejects.jump", "rejects.next", "rejects.prev", "rejects.reject_all", "rejects.dismiss",
                    "rejects.details", "rejects.group_duplicates", "rejects.group_reject_marked", "filter.suggested"):
            self._menu_add(suggestions, aid)
        self.menus["Cull"].addSeparator()
        self.add_menu_action("Cull", "cull.auto_advance")
        self.menus["Cull"].addSeparator()
        for n in range(1, 6):
            self.add_menu_action("Cull", f"rate.{n}")
        self.add_menu_action("Cull", "rate.0")
        filters = self.menus["View"].addMenu("Filter")
        self.menus["Filter"] = filters
        for title in ("all", "kept", "rejected", "unmarked"):
            self.add_menu_action("Filter", f"filter.mark_{title}")
        filters.addSeparator()
        for n in range(1, 6):
            self.add_menu_action("Filter", f"filter.min_{n}")
        self.add_menu_action("Filter", "filter.min_0")
        self.add_menu_action("Filter", "filter.unrated")
        filters.addSeparator()
        for name in TYPE_FILTERS:
            self.add_menu_action("Filter", f"filter.{name}")
        self.add_menu_action("Filter", "filter.clear")
        self.menus["Cull"].addSeparator()
        self.add_menu_action("Cull", "nav.next_unmarked")
        self.add_menu_action("Cull", "nav.prev_unmarked")
        self.add_menu_action("Cull", "folder.next")
        self.add_menu_action("Cull", "folder.prev")
        self.menus["Cull"].addSeparator()
        self.add_menu_action("Cull", "cull.finalize")
        self.add_menu_action("View", "view.smaller")
        self.add_menu_action("View", "view.larger")
        self.menus["View"].addSeparator()
        self.add_menu_action("View", "view.sort_time")
        self.add_menu_action("View", "view.sort_name")
        self.add_menu_action("View", "view.folder_sections")
        self.menus["View"].addSeparator()
        self.add_menu_action("View", "view.fullscreen")
        self.add_menu_action("View", "view.chrome")
        self.add_menu_action("Help", "help.reference")
        self.add_menu_action("Help", "help.shortcuts")
        self.add_menu_action("Help", "help.quick_start")
        self.menus["Help"].addSeparator()
        self.add_menu_action("Help", "help.about").setMenuRole(QAction.MenuRole.AboutRole)

    def add_menu_action(self, menu: str, action_id: str) -> QAction:
        action = self.registry.action(action_id)
        label = action.shortcut_label()
        qa = QAction(f"{action.title}\t{label}" if label else action.title, self)
        qa.setToolTip(f"{action.title} ({label})" if label else action.title)
        qa.triggered.connect(lambda _=False, aid=action_id: self.registry.trigger(aid))
        self.menus[menu].addAction(qa)
        self._menu_actions.append((action_id, qa))
        return qa

    # -- custom shortcuts ----------------------------------------------------------------------

    def _load_custom_shortcuts(self) -> None:
        import json

        try:
            data = json.loads(self.store.get_setting("keys.custom") or "{}")
        except ValueError:
            data = {}
        if isinstance(data, dict) and data:
            skipped = self.registry.apply_overrides({str(k): [str(x) for x in v] for k, v in data.items()
                                                     if isinstance(v, list)})
            if any(aid.startswith("export.") for aid in skipped):  # feature 009: context E retired
                QTimer.singleShot(0, lambda: self.notify(
                    "Custom keys of the old Export window were dropped: its actions are now in the Finish overview",
                    6000))

    def _on_bindings_changed(self) -> None:
        """Keys changed (Help ▸ Keyboard Shortcuts): save them and refresh every label."""
        import json

        if not self.store.read_only:
            self.store.set_setting("keys.custom", json.dumps(self.registry.overrides()))
        for aid, qa in self._menu_actions:
            action = self.registry.action(aid)
            label = action.shortcut_label()
            qa.setText(f"{action.title}\t{label}" if label else action.title)
            qa.setToolTip(f"{action.title} ({label})" if label else action.title)
        self.overlay.rebuild()
        self.update_key_hints()
        self.gallery.list.viewport().update()  # group-gallery header buttons show keys

    # -- starting over -----------------------------------------------------------------------

    def delete_all_data(self) -> None:
        """Delete everything LAICA created on this computer (reset), after a warning and the typed
        confirmation; LAICA closes afterwards."""
        from laica.platform import app_files
        from laica.ui.reset_dialog import ResetDialog

        if self._reset_override is not None:
            answer = self._reset_override()
        else:
            dialog = ResetDialog(self, app_files.inventory())
            accepted = dialog.exec() == ResetDialog.DialogCode.Accepted
            answer = (dialog.typed, dialog.keep_models.isChecked()) if accepted else None
            dialog.deleteLater()
        if answer is None or not ResetDialog.confirmed(answer[0]):
            return
        typed, keep_models = answer
        self.shutdown()  # stops the work and closes the people store (and an anonymous dataset)
        self.general_store.close()
        problems = app_files.delete_all(typed, keep_models=keep_models)
        text = ("All LAICA data was deleted. LAICA closes now; the next start begins fresh."
                if not problems else "Some files could not be deleted:\n" + "\n".join(problems[:8]))
        if self._reset_override is None:
            QMessageBox.information(self, "LAICA reset", text)
        self.reset_result = problems
        self._quit()

    def ask_reset_folder(self, folder: Path) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, "Clear culling progress",
                          f"Clear everything LAICA knows about “{folder.name}”?\n\n"
                          "Marks, ratings, groups and group names, the image analysis, the export log and "
                          "the cached thumbnails of this folder are removed, and the folder starts fresh. "
                          "Your photo files are not changed. This cannot be undone.", parent=self)
        ok = box.addButton("Clear progress", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is ok

    def reset_folder(self) -> None:
        """Forget this folder's culling state and caches, then open it again fresh."""
        if self.session is None:
            return
        if self.store.read_only:
            self.notify("The catalog is read-only: nothing can be cleared in this window", 4000)
            return
        folder = self.session.folder_path
        if not self.ask_reset_folder(folder):
            return
        self._generation += 1  # late results of this folder are ignored
        self.jobs.clear()
        self._regroup_timer.stop()
        self._meta_buffer.clear()
        self._desc_buffer.clear()
        self._persist_queue.submit(lambda: None).result()  # queued group saves first
        keys = []
        for it in self.model.items:
            src = it.preview_source
            keys.append(cache_key(folder / src.name, src.size_bytes, src.mtime_ns))
        from laica.core import anonymous
        from laica.imaging.thumbnail_cache import DatasetThumbCache, ThumbnailCache

        if self.thumb_cache_dir is not None and self.thumb_cache_dir.startswith(anonymous.THUMB_PREFIX):
            DatasetThumbCache(Path(self.thumb_cache_dir[len(anonymous.THUMB_PREFIX):])).discard(keys)
        elif self.thumb_cache_dir is not None:
            ThumbnailCache(Path(self.thumb_cache_dir), memory_bytes=0).discard(keys)
        for k in keys:
            self.thumb_memory.discard(k)
        self.store.forget_folder(folder)
        self.session = None  # nothing of the old session is saved again
        self.history = None
        self.grouping = None
        self.descriptors.clear()
        if self.stack.currentIndex() == COMPARE_PAGE:
            self.compare.stop()
        self.open_folder(folder)
        self.notify(f"Culling progress for {folder.name} cleared", 4000)

    def reset_all_settings(self) -> None:
        box = QMessageBox(QMessageBox.Icon.Question, "Reset settings",
                          "Set all settings and keyboard shortcuts back to LAICA's defaults?\n\n"
                          "Your culling progress and the list of recent folders are kept.", parent=self)
        ok = box.addButton("Reset", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not ok:
            return
        self.apply_default_settings()

    def apply_default_settings(self) -> None:
        """Reset preferences and shortcuts in the catalog and apply them to this window."""
        if self.store.read_only:
            return
        self.store.reset_settings()
        self.registry.reset_all()
        self.gallery.set_thumb_size(self.store.get_int("thumbnail_size"), save=False)
        self.set_chrome_hidden(self.store.get_bool("view.chrome_hidden"))
        self.set_sidebar_visible(self.sidebar_on)
        self.model.groups_enabled = self.store.get_bool("view.groups")
        self.gallery.delegate.show_type_badges = self.store.get_bool("view.type_badges")
        if self.gallery.list.group_rows != self.store.get_bool("view.group_gallery"):
            self.model.group_rows = self.store.get_bool("view.group_gallery")
            self.gallery.list.set_group_rows(self.model.group_rows)
        self.show_grouping(self.grouping)
        self.update_key_hints()
        self.suggestion_settings_changed()  # feature 006: the defaults apply at once
        self.notify("Settings and shortcuts reset to defaults", 3000)

    # -- contexts ------------------------------------------------------------------------

    def _owns(self, widget: QWidget) -> bool:
        """``widget`` belongs to this window (a dialog of another window does not set our context)."""
        w: QWidget | None = widget
        while w is not None:
            if w is self:
                return True
            w = w.parentWidget()
        return False

    def active_contexts(self) -> list[str]:
        modal = QApplication.activeModalWidget()
        if modal is not None and self._owns(modal):
            ctx = getattr(modal, "shortcut_context", None)
            return [ctx] if ctx else []
        if self.overlay.isVisible():
            return []
        page = self.stack.currentIndex()
        if page == LOUPE_PAGE and self.loupe.crop is not None:
            return [K]  # feature 017: only the crop tool's keys while it is open
        base = [L] if page == LOUPE_PAGE else [C] if page == COMPARE_PAGE else [G]
        if self.restore_banner is not None and self.restore_banner.has_focus_within():
            return [R, *base]
        if self.sidebar.people.has_focus_within():
            return [P, *base]  # feature 005: the People list's keys first
        return base

    @staticmethod
    def _is_mac() -> bool:
        import sys

        return sys.platform == "darwin"

    # -- banners -------------------------------------------------------------------------

    def show_banner(self, text: str, on_close: Callable[[], None] | None = None) -> InfoBanner:
        banner = InfoBanner(text, on_close)
        self.banner_slot.addWidget(banner)
        return banner

    def notify(self, text: str, ms: int = 2500) -> None:
        """Short feedback: in the status bar, or as a toast while the status bar is hidden (H10).

        ``ms == 0`` keeps a status-bar message until it is cleared; a toast always fades.
        """
        if self.statusBar().isVisible() or not self.isVisible():
            self.statusBar().showMessage(text, ms)
        else:
            self.toast.show_message(text, ms or 2500)

    def welcome_text(self) -> str:
        """Empty window: how to start and where help is (FR-009)."""
        def label(aid: str) -> str:
            return self.registry.action(aid).shortcut_label()

        return (
            "Open a folder to start culling\n\n"
            f"{label('file.open')}  ·  or drop a folder here\n\n"
            f"Keyboard shortcuts: {label('help.shortcuts')}  ·  "
            f"Help ▸ Keyboard Shortcuts ({label('help.reference')})"
        )

    # -- help (US1) ----------------------------------------------------------------------

    @property
    def shortcut_reference(self) -> ShortcutReference:
        if self._shortcut_reference is None:
            self._shortcut_reference = ShortcutReference(self.registry, self.active_contexts, self)
        return self._shortcut_reference

    def open_shortcut_reference(self) -> None:
        self.shortcut_reference.open()

    def _refresh_reference(self) -> None:
        if self._shortcut_reference is not None:
            self._shortcut_reference.refresh()

    def open_quick_start(self) -> QuickStartDialog:
        dialog = QuickStartDialog(self.registry, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.show()
        return dialog

    def open_about(self) -> AboutDialog:
        dialog = AboutDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.show()
        return dialog

    def set_empty_message(self, text: str) -> None:
        self.empty_label.setText(text)

    # -- full screen and chrome (US6) -----------------------------------------------------

    def toggle_fullscreen(self) -> None:
        """Full screen on the current screen; leaving restores maximised or normal (FR-026)."""
        if self.isFullScreen():
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
        else:
            self._was_maximized = self.isMaximized()
            self.showFullScreen()

    @property
    def chrome_hidden(self) -> bool:
        return self.store.get_bool("view.chrome_hidden")

    def toggle_chrome(self) -> None:
        self.set_chrome_hidden(not self.chrome_hidden)

    def set_chrome_hidden(self, hidden: bool) -> None:
        """Hide the status bar and, except on macOS (global menu bar), the menu bar (FR-027)."""
        self.statusBar().setVisible(not hidden)
        if not IS_MAC:
            self.menuBar().setVisible(not hidden)
        if hidden != self.chrome_hidden and not self.store.read_only:
            self.store.set_setting("view.chrome_hidden", "true" if hidden else "false")

    def _decision_feedback(self, text: str) -> None:
        """While the sidebar (with the counts) is hidden, confirm decisions with a toast."""
        if self.sidebar.isHidden() and self.session is not None:
            c = self.model.counts()
            self.notify(f"{text}    ✓ {c[Mark.KEEP]}  ✕ {c[Mark.REJECT]}  ○ {c[Mark.NONE]}", 1500)

    # -- file manager and clipboard (US7) --------------------------------------------------

    def current_file(self) -> Path | None:
        """The shown or selected item's file: the JPG of a pair, else its only image (US7)."""
        if self.session is None:
            return None
        key = self.loupe.key if self.stack.currentIndex() == LOUPE_PAGE else self.gallery.list.current_key()
        it = self.model.item(key) if key else None
        if it is None:
            return None
        files = it.jpeg_files or it.raw_files or it.image_files
        return self.session.folder_path / files[0].name if files else None

    def reveal_current(self) -> None:
        path = self.current_file()
        if path is not None and not reveal.reveal(path):
            self.notify("Could not open the file manager", 3000)

    def copy_current_path(self) -> None:
        path = self.current_file()
        if path is not None:
            QApplication.clipboard().setText(str(path))
            self.notify(f"Copied: {path}", 3000)

    # -- settings ------------------------------------------------------------------------

    def open_settings(self) -> None:
        from laica.ui.settings_dialog import SettingsDialog

        dialog = SettingsDialog(self, self.store, on_reset=self.reset_all_settings,
                                faces_enabled=lambda: self.people.store.enabled,
                                on_toggle_faces=self.toggle_faces_enabled,
                                on_clear_people=self.clear_all_people,
                                on_shortcuts=self.open_shortcut_reference,
                                on_suggestions=self.suggestion_settings_changed,
                                on_subjects=self.set_subjects_enabled,
                                on_setting=self.apply_setting,
                                on_download_models=lambda: self.offer_model_download(),
                                on_delete_all=self.delete_all_data)
        self.registry.attach(dialog)
        dialog.exec()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self._maybe_develop()
            self.loupe.setFocus()

    def apply_setting(self, key: str) -> None:
        """A preference changed in the settings (feature 009): apply it to this window at once."""
        on = self.store.get_bool(key)
        if key == "thumbnail_size":
            self.gallery.set_thumb_size(self.store.get_int(key), save=False)
        elif key == "view.groups":
            self.show_grouping(self.grouping, enabled=on)
        elif key == "view.group_gallery":
            if self.gallery.list.group_rows != on:
                self.store.set_setting(key, "true" if self.gallery.list.group_rows else "false")
                self.set_group_gallery(on)  # stores it again when it can switch
        elif key == "view.sidebar":
            self.set_sidebar_visible(on)
        elif key == "view.key_hints":
            self.update_key_hints()
        elif key == "view.type_badges":
            self.gallery.delegate.show_type_badges = on
            self.gallery.list.viewport().update()
        elif key == "view.sharpness_mask":
            self._set_mask_shown(on)
            self.loupe.update()
            self.compare.update()
        elif key == "compare.link_zoom" and self.compare.session is not None:
            self.compare.set_linked(on)
        elif key == "descriptions.enabled":
            self.set_descriptions_enabled(on)
        elif key == "groups.folder_names":
            if self.grouping is not None:
                self.show_grouping(self.grouping)
        elif key == "folders.subfolders":  # feature 012: reopen with or without the subfolders
            if self.session is not None and (self.scope is Scope.TREE) != on:
                self.open_folder(self.session.folder_path)
        elif key == "descriptions.group_names" and self.grouping is not None:
            self.show_grouping(self.grouping)

    def set_rating(self, rating: int) -> None:
        """Rate the selected item(s); never auto-advances (FR-012)."""
        if self.session is None or self.history is None:
            return
        keys = [k for k in self.decision_targets() if self.model.item(k) is not None]
        if not keys:
            return
        current = self.gallery.list.current_key()
        base_row = self.proxy.row_of(current) if current else None
        self.history.apply(rating_change(self.session, keys, rating))
        self._decision_feedback("★" * rating if rating else "Rating cleared")
        self.after_decision(keys, base_row, advance=False)

    # -- selection / status --------------------------------------------------------------

    def _on_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        self._save_view_timer.start()
        if self.stack.currentIndex() != LOUPE_PAGE:
            self.update_photo_info()
        if self.stacks and self.key_hints_on:  # the hints follow stacks (feature 004)
            self.update_key_hints()

    def current_item(self) -> Item | None:
        key = self.gallery.list.current_key()
        return self.model.item(key) if key else None

    def update_counts(self) -> None:
        """Folder, kept / rejected / unmarked / rated counts and progress (FR-020), in the sidebar."""
        if self.session is None:
            self.status.set_folder(None)
            self.status.set_counts(0, 0, 0, 0)
            return
        folder = self.session.folder_path
        # The photos per folder change only with the item list, not with decisions.
        items = self.model.items
        memo = getattr(self, "_folder_counts", None)
        if memo is None or memo[0] is not items or memo[1] != len(items):
            per: dict[str, int] = {}
            for it in items:
                per[it.subfolder] = per.get(it.subfolder, 0) + 1
            memo = (items, len(items), per)
            self._folder_counts = memo
        counts = memo[2]
        subs = ([(self.folder_title(f), counts[f]) for f in sorted(counts, key=folder_order_key)]
                if len(counts) > 1 or "" not in counts else [])
        self.status.set_folder(folder.name, str(folder), len(self.model.items), subs,
                               self.scan.unreadable if self.scan is not None else [])
        c = self.model.counts()
        rated = sum(1 for it in self.model.items if it.rating)
        suggested = sum(1 for e in self.rejects.entries.values() if not e.confirmed)
        self.status.set_counts(c[Mark.KEEP], c[Mark.REJECT], c[Mark.NONE], rated, suggested)

    def _save_view_state(self) -> None:
        if self.session is None or self._shut_down:
            return
        self.store.save_view_state(
            self.session.folder_path, self.gallery.list.current_key(), self.session.sort_order
        )

    # -- events --------------------------------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if self._dropped_folder(event) is not None:
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        folder = self._dropped_folder(event)
        if folder is not None:
            event.acceptProposedAction()
            self.open_folder(folder)

    @staticmethod
    def _dropped_folder(event: QDragEnterEvent | QDropEvent) -> Path | None:
        mime = event.mimeData()
        if not mime.hasUrls():
            return None
        for url in mime.urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if p.is_dir():
                    return p
                if p.is_file():
                    return p.parent
        return None

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.overlay.isVisible():
            parent = self.overlay.parentWidget()
            assert parent is not None
            self.overlay.setGeometry(parent.rect())

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self.shutdown()
        super().closeEvent(event)
