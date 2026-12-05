"""Main window: menus, gallery / large-view stack, info sidebar, banner slot, status bar, folder loading."""

from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Callable, Hashable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QModelIndex, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from laica.core import recent
from laica.core import stacks as stack_edits
from laica.core.faces import FilterMode, PersonFilter, is_auto_name
from laica.core.grouping import Grouping, merge, merge_many, move, regroup_all, split, suggest
from laica.core.history import DecisionHistory, mark_change, rating_change
from laica.core.imagetypes import stack_name
from laica.core.metadata import format_exposure
from laica.core.models import (
    DecisionChange,
    DevelopState,
    ExposureInfo,
    Fingerprint,
    FolderSession,
    Group,
    GroupingChange,
    Item,
    ItemMetadata,
    Mark,
    PanoPair,
    PeopleChange,
    PreviewState,
    RestoreDecision,
    SessionMatch,
    SortOrder,
    Stack,
    StackChange,
    StackOrigin,
    SuggestionChange,
)
from laica.core.navigation import find_unmarked
from laica.core.people_store import PeopleStore
from laica.core.recent import RecentFolder
from laica.core.rejects import FACE_SEEN, Level
from laica.core.scanner import FolderUnavailableError, diff_scan, scan_folder
from laica.core.session_store import SessionStore
from laica.core.similarity import DESCRIPTOR_VERSION, Descriptor
from laica.core.stacks import Frame, pano_pairs_needed, recognise
from laica.core.subjects import TOKEN, SubjectSign, subject_sign
from laica.imaging.decode_pool import (
    ThumbnailResult,
    analysis_pool,
    descriptor_batch_task,
    descriptor_signature,
    exposure_task,
    metadata_batch_task,
    panorama_pair_task,
    shared_pool,
    thumbnail_task,
)
from laica.imaging.prefetch import PREVIEW_EDGE_SCREEN, JobScheduler, PreviewScheduler, Priority
from laica.imaging.previews import PreviewImage, load_preview
from laica.imaging.raw_develop import DevelopResult, RawDeveloper
from laica.imaging.thumbnail_cache import DEFAULT_MEMORY_BYTES, THUMB_EDGE, ByteLRU, cache_key
from laica.platform import reveal
from laica.platform.paths import app_cache_dir
from laica.ui import theme
from laica.ui.compare_view import CompareView, ComparisonSession, Source
from laica.ui.folder_watcher import FolderWatcher
from laica.ui.gallery_model import (
    TYPE_FILTERS,
    GalleryFilterProxy,
    GalleryModel,
    SuggestionInfo,
    sort_items,
)
from laica.ui.gallery_view import DropTarget, GalleryView
from laica.ui.help_dialogs import AboutDialog, QuickStartDialog
from laica.ui.key_hints import KeyHints
from laica.ui.loupe_view import (
    QUALITY_DEVELOPED,
    QUALITY_FULL,
    QUALITY_SCREEN,
    QUALITY_THUMB,
    LoupeView,
    zoom_percent,
)
from laica.ui.people import PeopleController
from laica.ui.people_board import PeopleBoardDialog
from laica.ui.people_section import PeopleRow
from laica.ui.qt_util import GuiBridge, packed_to_qimage, pil_to_qimage, run_in_thread
from laica.ui.rejects import RejectsController
from laica.ui.restore_banner import RestoreBanner
from laica.ui.shortcut_overlay import ShortcutOverlay
from laica.ui.shortcut_reference import ShortcutReference
from laica.ui.shortcuts import ALL_CONTEXTS, IS_MAC, ActionRegistry, B, C, E, G, L, P, R, chord
from laica.ui.sidebar import InfoPanelContent, Sidebar
from laica.ui.status_items import StatusPanel, TaskTracker
from laica.ui.subjects import SubjectsController
from laica.ui.toast import Toast

EMPTY_PAGE, GALLERY_PAGE, LOUPE_PAGE, COMPARE_PAGE = 0, 1, 2, 3
TYPE_FILTER_BY_CHIP = {"HDR": "composites", "Brackets": "brackets", "Panoramas": "panoramas", "Plain": "plain"}
TYPE_CHIPS_BY_FILTER = {v: k for k, v in TYPE_FILTER_BY_CHIP.items()}
META_BATCH = 25  # items per metadata job (one process round trip, one GUI delivery)
FIRST_PAINT_GRACE_MS = 100  # background work waits for the gallery's first paint
EXPOSURE_CACHE_SIZE = 2000
DEVELOP_DELAY_MS = 300  # full RAW processing starts this long after the last zoom change
EXPOSURE_DELAY_MS = 150  # gallery: exposure data for the sidebar once navigation pauses
DESC_BATCH = 32  # photos per similarity-descriptor job (feature 003, research G3)
DESC_DEFER_MS = 3000  # feature 008: the analysis waits at most this long for the large view's photos
PANO_BATCH = 32  # neighbour pairs per panorama-shift job (feature 004, research T6)
REGROUP_DELAY_MS = 250  # new descriptors are applied to the grouping in bursts, not one by one


def valid_descriptors(items: list[Item], stored: dict[str, tuple[str, Descriptor]]) -> dict[str, Descriptor | None]:
    """Stored descriptors whose photo is unchanged and whose version is current (FR-006)."""
    result: dict[str, Descriptor | None] = {}
    for it in items:
        row = stored.get(it.base_key)
        if row is not None and row[0] == descriptor_signature(it) and row[1].version == DESCRIPTOR_VERSION:
            result[it.base_key] = row[1]
    return result


class InfoBanner(QFrame):
    """A slim, non-blocking message bar above the gallery."""

    def __init__(self, text: str, on_close: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.setObjectName("banner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 8, 6)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        lay.addWidget(self.label, 1)
        close = QPushButton("✕")
        close.setFlat(True)
        close.setFixedWidth(28)
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(self.close_banner)
        lay.addWidget(close)
        self._on_close = on_close

    def close_banner(self) -> None:
        self.hide()
        self.deleteLater()
        if self._on_close:
            self._on_close()


# Model analyses and measurements share one lane: together at most ANALYSIS_JOBS run at a time,
# so previews and thumbnails keep the CPU while browsing (feature 007 perf). Descriptors and
# panorama shifts stay in the background lane (grouping needs them first).
ANALYSIS_KINDS = ("face", "focus", "quality", "subjects", "subject_focus")
ANALYSIS_JOBS = 1


class MainWindow(QMainWindow):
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
        self._finalize_dialog: object | None = None
        self._export_dialog: Any = None
        self.last_finalize_result: object | None = None
        self.show_finalize_results = True
        self._generation = 0
        self._pending_meta: set[str] = set()
        self._meta_batches: dict[str, list[str]] = {}  # first item key → batch item keys
        self.bridge = GuiBridge()
        # Pure-Python EXIF parsing and off-screen thumbnails hold the GIL part of the time; capping
        # them keeps painting and input responsive (research R6, FR-030).
        self.jobs = JobScheduler(self._on_job_result_thread, limits={"meta": 2, "analysis": ANALYSIS_JOBS},
                                 groups=dict.fromkeys(ANALYSIS_KINDS, "analysis"),
                                 yield_to=(Priority.VIEWER_NEIGHBOUR, Priority.OFFSCREEN),
                                 background=(Priority.OFFSCREEN, 2))
        self.previews = PreviewScheduler(self.jobs, self._load_preview_job)
        # 512 px thumbnails: on disk (written by the decode processes) and in memory here.
        self.thumb_cache_dir = str(app_cache_dir())
        self.thumb_memory: ByteLRU[str, QImage] = ByteLRU(DEFAULT_MEMORY_BYTES, lambda q: q.sizeInBytes())
        # Thumbnails and metadata are decoded in worker processes (research R6): the
        # scheduler's threads only wait for them, so the GUI thread keeps the interpreter.
        self.decode_pool = shared_pool()
        self.decode_pool.warm()
        # Faces, quality and subjects: one low-priority process of their own (feature 007 perf)
        self.analysis_pool = analysis_pool()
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
            "pano": self._on_pano_result,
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
            layout = json.loads(self.store.get_setting("view.sidebar_layout") or "{}")
        except ValueError:
            layout = {}
        self.sidebar.restore_layout(layout if isinstance(layout, dict) else {})
        self.sidebar.sizes_changed.connect(self._save_sidebar_layout)
        # Feature 005: people (a separate database next to the catalog, research F7)
        self.people = PeopleController(self, PeopleStore(self.store.db_path.parent / "people.sqlite3"))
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
        self._mask_cache: OrderedDict[str, QImage] = OrderedDict()
        # Folder-wide information and background work in the status bar (change request)
        self.status = StatusPanel(self, lambda aid: self.registry.action(aid).shortcut_label())
        self.statusBar().addPermanentWidget(self.status)
        # Feature 008: the view (with the thumbnail size slider) and the filters live in the status bar
        self.status.attach_size_slider(self.gallery.size_slider)
        self.status.filter_clicked.connect(self.on_filter_chip)
        self.gallery.size_slider.valueChanged.connect(lambda _v: self.update_sidebar_view())
        self.tasks = TaskTracker({
            "Reading photo details": lambda: len(self._pending_meta),
            "Grouping similar photos": lambda: len(self._desc_pending),
            "Measuring panoramas": lambda: len(self._pano_pending),
            "Finding faces": lambda: len(self.people._pending),  # noqa: SLF001
            "Recognising subjects and objects": lambda: len(self.subjects._pending),  # noqa: SLF001
            "Checking sharpness and exposure": lambda: len(self.rejects._pending),  # noqa: SLF001
            "Checking faces for focus": lambda: len(self.rejects._focus_pending),  # noqa: SLF001
            "Checking subjects for focus": lambda: len(self.subjects._focus_pending),  # noqa: SLF001
        }, waiting={
            "Reading photo details": lambda: self._analysis_open() and not self.metadata_settled,
            "Grouping similar photos": lambda: self._analysis_open() and bool(self.descriptors_missing()),
            "Finding faces": self._faces_waiting,
            "Recognising subjects and objects": self._subjects_waiting,
            "Checking sharpness and exposure": self._quality_waiting,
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
                       lambda n=n: self.set_rating(n), group="Rate")
        r.register("rate.0", "Clear rating", ["0"], [G, L], lambda: self.set_rating(0), group="Rate")
        for key, title, mark in (("0", "all", None), ("1", "kept", Mark.KEEP), ("2", "rejected", Mark.REJECT),
                                 ("3", "unmarked", Mark.NONE)):
            r.register(f"filter.mark_{title}", f"Show {title}", [f"Mod+{key}"], [G, L],
                       lambda mark=mark: self.set_mark_filter(mark), group="Filter")
        for n in range(1, 6):
            r.register(f"filter.min_{n}", f"Show ≥ {n} star{'s' if n > 1 else ''}", [f"Shift+{n}"], [G, L],
                       lambda n=n: self.set_min_rating(n), group="Filter")
        r.register("filter.min_0", "Clear rating filter", ["Shift+0"], [G, L], lambda: self.set_min_rating(0),
                   group="Filter")
        r.register("filter.unrated", "Show unrated", ["Mod+4"], [G, L], lambda: self.set_unrated_only(True),
                   group="Filter")
        for n, (name, title) in enumerate(TYPE_FILTERS.items(), start=5):
            r.register(f"filter.{name}", f"Show {title.lower()}", [f"Mod+{n}"], [G, L],
                       lambda name=name: self.set_type_filter(name), group="Filter")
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

        # Export (feature 003 US4): actions in context E are routed to the open export overview.
        r.register("file.export", "Export kept photos by group…", ["Mod+E"], [G, L], self.open_export, group="File")
        exp = lambda name: (lambda: self._export_call(name))  # noqa: E731
        r.register("export.move", "Move the photos (when confirmed)", ["Mod+Enter", "Enter"], [E], exp("move"),
                   group="Export")
        r.register("export.cancel", "Cancel (nothing is moved)", ["Escape"], [E], exp("cancel"), group="Export")
        r.register("export.rename", "Rename the selected folder (and group)", ["F2"], [E], exp("rename_current"),
                   group="Export")
        r.register("export.show_unmarked", "Show unmarked photos instead", ["Mod+U"], [E], exp("show_unmarked"),
                   group="Export")

        # Finalize (US5): actions in context F are routed to the open overview dialog.
        r.register("cull.finalize", "Finalize: review and remove rejected files…", ["Mod+Enter"], [G, L],
                   self.open_finalize, group="Cull")
        fin = lambda name: (lambda: self._finalize_call(name))  # noqa: E731
        r.register("finalize.rows", "Move between rows", ["Down", "Up"], ["F"], group="Finalize")
        r.register("finalize.toggle", "Tick / untick file (photo row: all its images)", ["Space"], ["F"],
                   fin("toggle_current"), group="Finalize")
        r.register("finalize.take_out", "Take photo out of removal set", ["U", "Delete", "Backspace"], ["F"],
                   fin("take_out_current"), group="Finalize")
        r.register("finalize.confirm", "Confirm: move ticked files to Trash / finish culling", ["Mod+Enter"], ["F"],
                   fin("confirm"), group="Finalize")
        r.register("finalize.review_suggestions", "Review open suggestions", ["R"], ["F"],
                   fin("review_suggestions"), group="Finalize")
        r.register("finalize.cancel", "Cancel (no change on disk)", ["Escape"], ["F"], fin("reject"),
                   group="Finalize")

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
                       lambda dx=dx, dy=dy: self.loupe.pan(0.1 * dx, 0.1 * dy), group="Zoom")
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
        r.register("people.find", "Find person or object…", ["Mod+F"], [G, L], self.find_person, group="People")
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
        r.register("status.progress", "Culling progress details", ["Mod+Shift+I"], [G, L],
                   lambda: self.status.show_progress(), group="View")
        r.register("status.tasks", "Background work details", ["Mod+Shift+J"], [G, L],
                   lambda: self.status.show_tasks(), group="View")
        r.register("view.sharpness_mask", "Sharpness mask on / off", ["Shift+S"], [L, C], self.toggle_sharpness_mask,
                   group="View")
        board = lambda name: (lambda: self._board_call(name))  # noqa: E731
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
        lib = lambda name: (lambda: self._library_call(name))  # noqa: E731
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
                       lambda dx=dx, dy=dy: self._compare_do(lambda s: s.move_focus(dx, dy)), group="Comparison")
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
                       [str(n)], [C], lambda n=n: self._compare_rate(n), group="Comparison")
            r.register(f"compare.threshold_{n}", f"Compare photos with ≥ {n}★" if n else "Compare all photos",
                       [f"Shift+{n}"], [C], lambda n=n: self.compare_threshold(n), group="Comparison")
        r.register("compare.zoom_toggle", "Zoom: fit ↔ 100% (all photos)", ["Z"], [C],
                   lambda: self.compare.toggle_zoom(self._compare_pointer()), group="Comparison")
        r.register("compare.zoom_in", "Zoom in (all photos)", ["Plus"], [C], lambda: self.compare.step_zoom(+1),
                   group="Comparison")
        r.register("compare.zoom_out", "Zoom out (all photos)", ["Minus"], [C], lambda: self.compare.step_zoom(-1),
                   group="Comparison")
        r.register("compare.finish", "Done: keep the remaining photos", ["Enter"], [C], self.compare_finish,
                   group="Comparison")
        r.register("compare.close", "Leave comparison (no further mark)", ["Escape"], [C], self.close_compare,
                   group="Comparison")

        self.add_menu_action("File", "file.open")
        self.recent_menu = self.menus["File"].addMenu("Open Recent")
        self.recent_menu.setToolTipsVisible(True)
        self.recent_menu.aboutToShow.connect(self._build_recent_menu)
        self.menus["File"].addSeparator()
        self.add_menu_action("File", "file.export")
        self.add_menu_action("File", "file.reset_folder")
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
        self.menus["Group"].addSeparator()
        self.add_menu_action("Group", "group.regroup")
        self.add_menu_action("Edit", "edit.undo")
        self.add_menu_action("Edit", "edit.redo")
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
        self.menus["Cull"].addSeparator()
        self.add_menu_action("Cull", "cull.finalize")
        self.add_menu_action("View", "view.smaller")
        self.add_menu_action("View", "view.larger")
        self.menus["View"].addSeparator()
        self.add_menu_action("View", "view.sort_time")
        self.add_menu_action("View", "view.sort_name")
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
            self.registry.apply_overrides({str(k): [str(x) for x in v] for k, v in data.items()
                                           if isinstance(v, list)})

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
        from laica.imaging.thumbnail_cache import ThumbnailCache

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
        label = lambda aid: self.registry.action(aid).shortcut_label()  # noqa: E731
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

    # -- opening a folder ----------------------------------------------------------------

    def choose_folder(self) -> None:
        start = str(self.session.folder_path.parent) if self.session else str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Open folder", start)
        if folder:
            self.open_folder(Path(folder))

    def open_folder(self, folder: Path) -> None:
        self.flush_metadata(background=False)
        self._save_view_state()
        self._generation += 1
        gen = self._generation
        self.jobs.clear()
        self.watcher.stop()
        self._pending_meta.clear()
        self._meta_batches.clear()
        self.tasks.reset()
        self._reset_grouping_work()
        self.notify(f"Opening {folder} …", 0)
        store = self.store
        extra: dict[str, Any] = {}

        pending_saves = self._persist_queue.submit(lambda: None)  # queued after any group save

        people = self.people
        rejects = self.rejects
        subjects = self.subjects

        def work() -> FolderSession:
            pending_saves.result()  # groups saved for the previous folder are in the catalog first
            session = store.open(folder, scan_folder(folder))
            # Stored groups and descriptors (feature 003, SC-003): shown with the gallery.
            descs = valid_descriptors(session.items, store.load_descriptors(folder))
            stored = store.load_groups(folder)
            extra["descriptors"] = descs
            extra["stored"] = Grouping(stored, session.items) if stored else None
            extra["stacks"] = store.load_stacks(folder)
            extra["dismissed"] = store.dismissed_sets(folder)
            extra["pano_pairs"] = store.load_pano_pairs(folder)
            extra["people"] = people.load(SessionStore.key(folder), session.items)
            extra["rejects"] = rejects.load(folder)
            extra["subjects"] = subjects.load(folder)
            if stored:
                extra["grouping"] = suggest(session.items, descs, keep=extra["stored"],
                                            folder=SessionStore.key(folder), stacks=extra["stacks"])
            return session

        run_in_thread(self.bridge, work, lambda res: self._on_session_loaded(gen, folder, res, extra))

    def _on_session_loaded(self, gen: int, folder: Path, result: object,
                           extra: dict[str, Any] | None = None) -> None:
        if gen != self._generation:
            return
        self.statusBar().clearMessage()
        if isinstance(result, FolderUnavailableError):
            self.session = None
            self.model.set_items([])
            self.set_empty_message(f"The folder is not available:\n{folder}\n\n{result}")
            self.stack.setCurrentIndex(EMPTY_PAGE)
            return
        if isinstance(result, Exception):
            self.set_empty_message(f"Could not open the folder:\n{result}")
            self.stack.setCurrentIndex(EMPTY_PAGE)
            return
        assert isinstance(result, FolderSession)
        session = result
        self.session = session
        self.history = DecisionHistory(self.store, session)
        self.history.on_change = self._on_history_change
        self.history.on_grouping_change = self._on_grouping_change
        folder_path = session.folder_path
        self.history.write_groups = lambda groups, removed: self._persist_queue.submit(
            self.store.save_groups, folder_path, groups, removed)
        history = self.history
        self.history.on_stack_change = self._on_stack_change
        self.history.write_people = self.people.write
        self.history.on_people_change = self.people.changed
        self.history.write_suggestions = lambda states: self._persist_queue.submit(
            self.store.save_suggestion_states, folder_path, states)
        self.history.on_suggestion_change = self._on_suggestion_change
        self.history.write_stacks = lambda st, removed, dismiss, undismiss: self._persist_queue.submit(
            history._store_stacks, st, removed, dismiss, undismiss)  # noqa: SLF001
        self.gallery.list.folder_key = SessionStore.key(session.folder_path)
        self._close_restore_banner()
        self.setWindowTitle(f"{session.folder_path.name} — LAICA")
        self._remember_recent(session.folder_path)
        self.model.thumbs.clear()
        self.exposure_cache.clear()
        self.screen_cache.clear()
        self.full_cache.clear()
        self._cancel_develop()
        self.loupe.clear()
        self.compare.stop()
        self.proxy.clear_filters()
        self.update_filter_label()
        extra = extra or {}
        self.descriptors = dict(extra.get("descriptors", {}))
        self.grouping = extra.get("grouping")
        self.model.grouping = self.grouping
        self.stacks = list(extra.get("stacks", []))
        self.dismissed = set(extra.get("dismissed", set()))
        signatures = {it.base_key: it.signature for it in session.items}
        self.pano_pairs = {k: p for k, p in extra.get("pano_pairs", {}).items()
                           if signatures.get(p.a) == p.signature_a and signatures.get(p.b) == p.signature_b}
        self._pano_pending.clear()
        self._pano_batches.clear()
        self._pano_buffer.clear()
        self.model.open_stacks.clear()
        self.model.set_items(session.items, self._initial_order(session))
        self.model.set_stacks(self.stacks)
        self.proxy.person_filter = None
        self._last_person_filter = None
        self.people.folder_loaded(SessionStore.key(session.folder_path), extra.get("people"))
        self.subjects.folder_loaded(SessionStore.key(session.folder_path), session.items, extra.get("subjects"))
        self.rejects.folder_loaded(SessionStore.key(session.folder_path), session.items, extra.get("rejects"))
        if self._pending_person_filter is not None:
            self.proxy.person_filter = PersonFilter(frozenset({self._pending_person_filter}))
            self._last_person_filter = self.proxy.person_filter
            self._pending_person_filter = None
        self.proxy.refilter()
        if self.grouping is not None:
            self._persist_grouping(extra.get("stored"), self.grouping)
        self.watcher.watch(session.folder_path)
        if not session.items:
            self.set_empty_message(
                f"No supported images in\n{session.folder_path}\n\n"
                "LAICA shows JPEG and camera RAW files (CR2, CR3, NEF, ARW, RAF, ORF, RW2, PEF, DNG …)."
            )
            self.stack.setCurrentIndex(EMPTY_PAGE)
        else:
            self.stack.setCurrentIndex(GALLERY_PAGE)
            row = self.proxy.row_of(session.last_selected_key) if session.last_selected_key else None
            self.gallery.list.select_row(row if row is not None else 0)
            self.gallery.list.setFocus()
        self.update_counts()
        # The gallery's first layout and paint is the heaviest GUI moment of a load. Metadata and
        # off-screen thumbnails start right after it, so they don't compete with it (FR-030);
        # visible thumbnails are requested by the paint itself.
        self.metadata_settled = False
        gen = self._generation
        QTimer.singleShot(FIRST_PAINT_GRACE_MS, lambda: self._start_background_work(gen, session))
        self.after_session_loaded()

    def _start_background_work(self, gen: int, session: FolderSession) -> None:
        if gen != self._generation or self.session is not session or self._shut_down:
            return
        self._start_metadata_pass(session.items)
        self._queue_offscreen_thumbnails()

    def after_session_loaded(self) -> None:
        """Hook for later stories (e.g. moved-folder restore)."""

    @staticmethod
    def _initial_order(session: FolderSession) -> SortOrder:
        if session.sort_order is SortOrder.CAPTURE_TIME and all(
            it.capture_time is not None for it in session.items
        ):
            return SortOrder.CAPTURE_TIME
        return SortOrder.FILE_NAME  # capture-time order is applied once metadata is read

    # -- metadata pass -------------------------------------------------------------------

    def _start_metadata_pass(self, items: list[Item]) -> None:
        assert self.session is not None
        self.metadata_settled = False
        folder = self.session.folder_path
        gen = self._generation
        todo = [it for it in items if not it.missing and not self.metadata_complete(it)]
        # Batches: one process round trip and one GUI delivery per META_BATCH items keeps the
        # GUI process's own share of the work small (research R6, FR-030).
        for start in range(0, len(todo), META_BATCH):
            batch = todo[start:start + META_BATCH]
            self._pending_meta.update(it.base_key for it in batch)
            self._meta_batches[batch[0].base_key] = [it.base_key for it in batch]
            self.jobs.submit(("meta", batch[0].base_key), Priority.METADATA,
                             lambda batch=batch: (gen, self.compute_metadata(batch, folder)))
        if not self._pending_meta:
            self._on_metadata_pass_done()

    def metadata_complete(self, it: Item) -> bool:
        # Feature 004: catalogs written before the maker-note reader lack the item's ShotInfo.
        return it.capture_time is not None and it.fingerprint is not None and it.shot is not None

    def compute_metadata(self, items: list[Item], folder: Path) -> object:
        """Runs on a worker thread: metadata plus the photo fingerprint (FR-017a), per item."""
        return self.decode_pool.run(metadata_batch_task, items, folder)

    def apply_metadata(self, it: Item, result: object) -> None:
        assert self.session is not None
        assert isinstance(result, tuple)
        meta, fp = result
        assert isinstance(meta, ItemMetadata) and isinstance(fp, Fingerprint)
        it.capture_time = meta.capture_time
        it.capture_time_is_fallback = meta.is_fallback
        it.orientation = meta.orientation
        it.full_width, it.full_height = meta.full_width, meta.full_height
        it.fingerprint, it.fingerprint_is_fallback = fp.value, fp.is_fallback
        it.shot = meta.shot
        self._meta_buffer.append((it.base_key, meta, fp, it.largest_image_size))
        if not self._meta_flush.isActive():
            self._meta_flush.start()

    def _on_metadata_result(self, key: Hashable, result: Any) -> None:
        if isinstance(result, Exception) or self.session is None:
            # The whole batch failed; its items keep their fallback order.
            assert isinstance(key, tuple)
            self._pending_meta.difference_update(self._meta_batches.pop(key[1], [key[1]]))
            if not self._pending_meta and self.session is not None:
                self._on_metadata_pass_done()
            return
        gen, payload = result
        if gen != self._generation:
            return
        assert isinstance(key, tuple)
        self._meta_batches.pop(key[1], None)
        refreshed = []
        for item_key, item_result in payload:
            it = self.model.item(item_key)
            if it is not None:
                self.apply_metadata(it, item_result)
                refreshed.append(item_key)
            self._pending_meta.discard(item_key)
        self.model.refresh(refreshed)
        shown = self.shown_item()
        if shown is not None and shown.base_key in refreshed:
            self.update_photo_info()
        if not self._pending_meta:
            self._on_metadata_pass_done()

    def flush_metadata(self, then: Callable[[], None] | None = None, background: bool = True) -> None:
        """Write buffered metadata in one transaction, off the GUI thread by default."""
        self._meta_flush.stop()
        rows, self._meta_buffer = self._meta_buffer, []
        if not rows or self.session is None:
            if then is not None:
                then()
            return
        folder, store = self.session.folder_path, self.store
        if not background:
            store.save_metadata_many(folder, rows)
            if then is not None:
                then()
            return
        gen = self._generation

        def done(_result: object) -> None:
            if then is not None and gen == self._generation and not self._shut_down:
                then()

        run_in_thread(self.bridge, lambda: store.save_metadata_many(folder, rows), done)

    def _on_metadata_pass_done(self) -> None:
        self.flush_metadata(then=self._after_metadata_flushed)

    def _after_metadata_flushed(self) -> None:
        if self.session is not None and self.session.sort_order is SortOrder.CAPTURE_TIME:
            self._resort(SortOrder.CAPTURE_TIME)
        self.after_metadata_pass()
        self.gallery.set_box_ratio(self.thumbnail_box_ratio())
        self.metadata_settled = True
        self.recognise_stacks()
        self.update_photo_info()
        self.start_grouping()

    def thumbnail_box_ratio(self) -> float:
        """Height / width of the thumbnail box: the landscape shape if (almost) every photo is
        landscape (no empty band above the photos), else square."""
        aspects = []
        for it in self.model.items:
            if not it.full_width or not it.full_height:
                continue
            w, h = it.full_width, it.full_height
            if it.orientation in (5, 6, 7, 8):
                w, h = h, w
            aspects.append(h / w)
        if not aspects:
            return 1.0
        landscape = [a for a in aspects if a <= 0.85]
        if len(landscape) < 0.9 * len(aspects):
            return 1.0
        return max(landscape)

    # -- photo groups (feature 003, research G3) -----------------------------------------------

    def _reset_grouping_work(self) -> None:
        self._regroup_timer.stop()
        self._desc_deferred = False
        self._desc_defer_timer.stop()
        self._desc_pending.clear()
        self._desc_batches.clear()
        self._flush_descriptors()
        self.rejects.flush()
        self.subjects.flush()
        self._grouping_epoch += 1
        self._grouping_again = False

    @property
    def grouping_settled(self) -> bool:
        """Metadata read, every photo analysed and the latest suggestion applied."""
        return (self.session is not None and self.metadata_settled and not self._desc_pending
                and not self._desc_deferred and not self._grouping_busy and not self._regroup_timer.isActive())

    def start_grouping(self) -> None:
        """After the metadata pass: group by time now, then refine as photos are analysed."""
        if self.session is None or self._shut_down:
            return
        self.request_regroup(immediate=True)
        if self._viewer_waiting():
            # Feature 008 (research R3): the large view is open and its photo or neighbours are not
            # loaded yet — the analysis starts once they are (or after DESC_DEFER_MS at the latest).
            self._desc_deferred = True
            self._desc_defer_timer.start()
            return
        self._start_analysis()

    def _viewer_waiting(self) -> bool:
        """The large view shows a photo whose image or ±1 neighbours (at the needed size) are missing."""
        if self.stack.currentIndex() != LOUPE_PAGE or self.loupe.key is None:
            return False
        zoomed = self.loupe.zoomed
        for k in [self.loupe.key, *self._neighbour_keys(1)]:
            it = self.model.item(k)
            if it is None or it.missing:
                continue
            if self.screen_cache.get(k) is None or (zoomed and k not in self.full_cache):
                return True
        return False

    def _resume_analysis(self) -> None:
        if not self._desc_deferred or self.session is None or self._shut_down:
            return
        self._desc_deferred = False
        self._desc_defer_timer.stop()
        self._start_analysis()

    def _start_analysis(self) -> None:
        self.queue_descriptors()
        if not self._desc_pending:
            self.queue_pano_pairs()
            self.people.start()  # feature 005: faces after the analysis
            self.subjects.start()  # feature 007: subjects first — the suggestions judge them
            self.rejects.start()  # feature 006: quality measurements

    def descriptors_missing(self) -> list[Item]:
        return [it for it in self.model.items
                if not it.missing and it.base_key not in self.descriptors and it.base_key not in self._desc_pending]

    def queue_descriptors(self) -> None:
        """Similarity descriptors for photos without a valid one, after all thumbnail work (P4)."""
        if self.session is None:
            return
        folder, gen, cache_dir = self.session.folder_path, self._generation, self.thumb_cache_dir
        todo = self.descriptors_missing()
        for start in range(0, len(todo), DESC_BATCH):
            batch = todo[start:start + DESC_BATCH]
            keys = [it.base_key for it in batch]
            self._desc_pending.update(keys)
            self._desc_batches[keys[0]] = keys
            self.jobs.submit(("desc", keys[0]), Priority.ANALYSIS,
                             lambda batch=batch: (gen, self.decode_pool.run(descriptor_batch_task, batch, folder,
                                                                            cache_dir)))

    def _on_descriptor_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        keys = self._desc_batches.pop(str(key[1]), [str(key[1])])
        if isinstance(result, Exception):
            rows: list[tuple[str, str, bytes | None]] = [(k, "", None) for k in keys]
        else:
            gen, rows = result
            if gen != self._generation:
                return
        for item_key, sig, data in rows:
            desc = None
            if data:
                try:
                    desc = Descriptor.from_bytes(data)
                except ValueError:
                    desc = None
            self.descriptors[item_key] = desc
            if desc is not None and sig:
                self._desc_buffer.append((item_key, sig, desc))
            self._desc_pending.discard(item_key)
        if not self._desc_pending or len(self._desc_buffer) >= 256:
            self._flush_descriptors()
        self.request_regroup(immediate=not self._desc_pending)
        if not self._desc_pending:
            self.queue_pano_pairs()  # feature 004: patterns need the analysis first
            self.people.start()  # feature 005: faces after the descriptors
            self.subjects.start()  # feature 007: subjects first — the suggestions judge them
            self.rejects.start()  # feature 006: quality measurements after the subjects

    def _flush_descriptors(self) -> None:
        rows, self._desc_buffer = self._desc_buffer, []
        if not rows or self.session is None:
            return
        folder, store = self.session.folder_path, self.store
        if self._shut_down:
            store.save_descriptors(folder, rows)
        else:
            run_in_thread(self.bridge, lambda: store.save_descriptors(folder, rows), lambda _r: None)

    def request_regroup(self, immediate: bool = False) -> None:
        self._regroup_timer.start(0 if immediate else REGROUP_DELAY_MS)

    def _resegment(self) -> None:
        """Run ``suggest`` on a worker thread; the result is applied on the GUI thread."""
        if self.session is None or self._shut_down:
            return
        if self._grouping_busy:
            self._grouping_again = True
            return
        items = list(self.model.items)
        descs: dict[str, Descriptor | None] = dict(self.descriptors)
        for it in items:
            if it.missing:
                descs.setdefault(it.base_key, None)  # no file to analyse: counts as analysed
        keep, epoch, gen = self.grouping, self._grouping_epoch, self._generation
        fkey = SessionStore.key(self.session.folder_path)
        stacks = list(self.stacks)
        signs = self.subject_signs()
        self._grouping_busy = True
        run_in_thread(self.bridge, lambda: suggest(items, descs, keep=keep, folder=fkey, stacks=stacks,
                                                   subjects=signs),
                      lambda res: self._on_suggested(gen, epoch, res))

    def subject_signs(self) -> dict[str, SubjectSign | None] | None:
        """Feature 007 (rule 4b): the subject sign of every analysed photo; persons from the found
        faces while face recognition is on. None while subjects are off."""
        sc = self.subjects
        if not sc.enabled:
            return None
        faces_on = self.people.active
        out: dict[str, SubjectSign | None] = {}
        for it in self.model.items:
            key = it.base_key
            if it.missing:
                out[key] = None
            elif sc.analysed(key):
                persons = ([f.box for f in self.people.faces_in_photo(key) if f.state.value != "IGNORED"]
                           if faces_on else None)
                out[key] = subject_sign(sc.info(key), persons)
        return out

    def _on_suggested(self, gen: int, epoch: int, result: object) -> None:
        self._grouping_busy = False
        if gen != self._generation or self._shut_down or self.session is None:
            return
        if epoch != self._grouping_epoch or self._grouping_again:
            self._grouping_again = False
            self.request_regroup(immediate=True)
            return
        if not isinstance(result, Grouping):
            return  # an error: keep the current grouping
        if result.same_as(self.grouping):
            return
        old = self.grouping
        self.show_grouping(result)
        self._persist_grouping(old, result)

    def _persist_grouping(self, old: Grouping | None, new: Grouping) -> None:
        """Write the suggested groups that differ from ``old`` (the catalog's state).

        Off the GUI thread; dropped inside the store's transaction if the user edited the
        grouping in the meantime (their edit is already saved and wins).
        """
        if self.session is None or self.store.read_only:
            return
        before = {g.id: g for g in old.groups} if old is not None else {}
        changed = [g for g in new.groups if before.get(g.id) != g]
        keep_ids = {g.id for g in new.groups}
        removed = [gid for gid in before if gid not in keep_ids]
        if not changed and not removed:
            return
        folder, store, epoch, replace_all = self.session.folder_path, self.store, self._grouping_epoch, old is None
        current = lambda: self._grouping_epoch == epoch  # noqa: E731
        self._persist_queue.submit(store.save_groups, folder, changed, removed, replace_all=replace_all,
                                   only_if=current)

    def show_grouping(self, grouping: Grouping | None, enabled: bool | None = None) -> None:
        """Show a grouping in the gallery; the current photo and the selection stay (FR-005)."""
        lst = self.gallery.list
        current = lst.current_key()
        selected = set(lst.selected_keys())
        before = self.model.keys()
        old_groups = list(self.grouping.groups) if self.grouping is not None else []
        self.grouping = grouping
        if grouping is not None:
            self.rejects.groups_changed(old_groups, grouping.groups)  # feature 006: duplicate switch
        self.model.set_grouping(grouping, enabled)
        self._sync_band_titles()
        lst_free = self.gallery.list.group_flow or self.gallery.list.group_rows
        if lst_free and self.model.keys() == before:
            self.gallery.list.doItemsLayout()  # same order, other groups: gaps and rows move
        if self.model.keys() != before:
            self.proxy.invalidate()
            self._restore_selection(current, selected)
            shown = self.loupe.key if self.stack.currentIndex() == LOUPE_PAGE else None
            row = self.proxy.row_of(shown) if shown else None
            if row is not None:
                self._loupe_row = row
        self.gallery.list.update_current_group()
        self.update_sidebar_view()
        self.update_photo_info()
        if self.rejects.dup_groups or self.rejects.duplicates_everywhere:
            self.rejects.recompute()

    def _sync_band_titles(self) -> None:
        on = self.model.groups_shown and self.model.groups_enabled and not self.gallery.list.group_rows
        self.gallery.set_band_titles(on)

    @property
    def groups_visible(self) -> bool:
        return self.model.groups_shown

    def toggle_type_badges(self) -> None:
        """Type badges on the thumbnails on / off (feature 004), remembered."""
        on = not self.gallery.delegate.show_type_badges
        self.gallery.delegate.show_type_badges = on
        if not self.store.read_only:
            self.store.set_setting("view.type_badges", "true" if on else "false")
        self.gallery.list.viewport().update()
        self.notify("Type badges shown" if on else "Type badges hidden", 2000)

    def toggle_groups(self) -> None:
        on = not self.model.groups_enabled
        if not self.store.read_only:
            self.store.set_setting("view.groups", "true" if on else "false")
        self.show_grouping(self.grouping, enabled=on)
        if on and self.session is not None and self.session.sort_order is not SortOrder.CAPTURE_TIME:
            self.notify("Groups are shown when sorted by capture time", 3000)
        else:
            self.notify("Groups shown" if on else "Groups hidden", 2000)

    # -- correcting groups (US2) ---------------------------------------------------------------

    def _can_edit_groups(self) -> bool:
        if self.session is None or self.history is None or self.grouping is None:
            return False
        if not self.groups_visible:
            self.notify("Groups are hidden: show them to change them", 3000)
            return False
        if self.store.read_only:
            self.notify("The catalog is read-only: group changes cannot be saved", 4000)
            return False
        return True

    def current_group(self) -> Group | None:
        if self.grouping is None:
            return None
        key = self.loupe.key if self.stack.currentIndex() == LOUPE_PAGE else self.gallery.list.current_key()
        return self.grouping.find(key) if key else None

    def apply_grouping_change(self, result: tuple[Grouping, GroupingChange] | None) -> bool:
        """Apply a user edit through the shared history (undoable, saved at once)."""
        if result is None or self.history is None:
            return False
        _new, change = result
        self._grouping_epoch += 1  # a suggestion running in the background is now stale
        self.history.apply_grouping(change)
        return True

    def _on_grouping_change(self, change: GroupingChange, groups: tuple[Group, ...],
                            removed: tuple[str, ...]) -> None:
        """Every applied, undone or redone grouping edit (history callback)."""
        if self.grouping is None or self.session is None:
            return
        self._grouping_epoch += 1
        self.show_grouping(self.grouping.replaced(removed, groups))

    def merge_group(self, direction: int) -> None:
        if not self._can_edit_groups():
            return
        assert self.grouping is not None
        g = self.current_group()
        other = self.grouping.neighbour(g, direction) if g is not None else None
        if g is None or other is None:
            self.notify("No next group" if direction > 0 else "No previous group", 2500)
            return
        self.apply_grouping_change(merge(self.grouping, g, other))
        self.notify(f"Merged with the {'next' if direction > 0 else 'previous'} group", 2000)

    def split_group(self) -> None:
        if not self._can_edit_groups():
            return
        assert self.grouping is not None
        key = self.gallery.list.current_key()
        g = self.grouping.find(key) if key else None
        if key is None or g is None:
            return
        if g.members[0] == key:
            self.notify("This is the group's first photo: select a later photo to split before it", 3500)
            return
        self.apply_grouping_change(split(self.grouping, g, key, stacks=self.stacks))
        self.notify("Group split", 2000)

    def move_to_group(self, direction: int) -> None:
        if not self._can_edit_groups():
            return
        assert self.grouping is not None
        g = self.current_group()
        target = self.grouping.neighbour(g, direction) if g is not None else None
        if g is None or target is None:
            self.notify("No next group" if direction > 0 else "No previous group", 2500)
            return
        keys = [k for k in self.decision_targets() if self.grouping.find(k) is not None]
        if self.apply_grouping_change(move(self.grouping, keys, target, stacks=self.stacks)):
            n = len(keys)
            self.notify(f"Moved {n} photo{'s' if n != 1 else ''} to the {'next' if direction > 0 else 'previous'} group",
                        2000)

    def on_group_drop(self, keys: list[str], target: DropTarget) -> None:
        """Drag and drop (FR-013): into the target group, or a new group at a boundary."""
        if not self._can_edit_groups():
            return
        assert self.grouping is not None
        group = None if target.new_group or target.group_id is None else self.grouping.by_id(target.group_id)
        if not target.new_group and group is None:
            return
        self.apply_grouping_change(move(self.grouping, keys, group, stacks=self.stacks))

    def start_rename(self) -> None:
        """F2 / click / pill double-click: edit the current group's name in the sidebar (US5)."""
        if not self._can_edit_groups():
            return
        g = self.current_group()
        if g is None:
            return
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.close_loupe()  # the name is edited where it is shown: in the gallery
        assert self.grouping is not None
        rows = [r for r in (self.proxy.row_of(k) for k in g.members) if r is not None]
        if not rows:
            return
        self._renaming = g.id
        if not self.gallery.list.start_rename(g.id, self.grouping.display_name(g), min(rows)):
            self._renaming = None

    def finish_rename(self, group_id: str, text: str) -> None:
        gid = group_id or self._renaming
        self._renaming = None
        g = self.grouping.by_id(gid) if self.grouping is not None and gid else None
        if g is not None and not self.store.read_only and self.grouping is not None:
            from laica.core.grouping import rename

            try:
                if (text or None) != g.name:
                    self.apply_grouping_change(rename(self.grouping, g, text))
            except ValueError as exc:
                self.notify(f"Not renamed: {exc}", 3500)
        self.update_photo_info()
        self.focus_main_view()

    def _selected_groups(self) -> list[Group]:
        if self.grouping is None:
            return []
        groups: dict[str, Group] = {}
        for k in self.gallery.list.selected_keys():
            g = self.grouping.find(k)
            if g is not None:
                groups.setdefault(g.id, g)
        return list(groups.values())

    def merge_selected_groups(self) -> None:
        """J: the groups of all selected photos become one group (undoable)."""
        if not self._can_edit_groups():
            return
        assert self.grouping is not None
        groups = self._selected_groups()
        if len(groups) < 2:
            self.notify("Select photos of at least two groups to merge them", 3000)
            return
        if self.apply_grouping_change(merge_many(self.grouping, groups)):
            self.notify(f"Merged {len(groups)} groups", 2500)

    def group_from_selection(self) -> None:
        """Shift+J: exactly the selected photos form a new group of their own (undoable)."""
        if not self._can_edit_groups():
            return
        assert self.grouping is not None
        keys = [k for k in self.gallery.list.selected_keys() if self.grouping.find(k) is not None]
        if self.apply_grouping_change(move(self.grouping, keys, None, stacks=self.stacks)):
            n = len(keys)
            self.notify(f"New group of {n} photo{'s' if n != 1 else ''}", 2500)
        else:
            self.notify("The selected photos already form a group", 2500)

    # -- stacks (feature 004) ------------------------------------------------------------------

    def recognise_stacks(self) -> None:
        """Form the folder's stacks from the camera markings (and, once analysed, the patterns)."""
        if self.session is None or self._shut_down:
            return
        frames = self._stack_frames()
        fkey = SessionStore.key(self.session.folder_path)
        new = recognise(frames, folder=fkey, stored=self.stacks, dismissed=self.dismissed,
                        descriptors=self.descriptors, pano_pairs=self.pano_pairs)
        if new == self.stacks:
            return
        self._show_stacks(new)
        if not self.store.read_only:
            self._persist_queue.submit(self.store.save_stacks, self.session.folder_path, list(new),
                                       replace_all=True)
        if self.grouping is not None:
            self.request_regroup(immediate=True)

    def _stack_frames(self) -> list[Frame]:
        items = [it for it in sort_items(list(self.model.items), SortOrder.CAPTURE_TIME) if not it.missing]
        return [Frame(it.base_key, it.capture_time, it.display_name, it.shot) for it in items]

    def queue_pano_pairs(self) -> None:
        """Measure the shifts the panorama rule needs (research T6), after the descriptors and at
        analysis priority; then recognise again with the patterns."""
        if self.session is None or self._shut_down:
            return
        frames = self._stack_frames()
        need = [p for p in pano_pairs_needed(frames, self.stacks)
                if p not in self.pano_pairs and p not in self._pano_pending]
        if not need:
            if not self._pano_pending:
                self.recognise_stacks()
            return
        folder, gen, cache_dir = self.session.folder_path, self._generation, self.thumb_cache_dir
        for start in range(0, len(need), PANO_BATCH):
            batch = need[start:start + PANO_BATCH]
            pairs = [(a, b) for k1, k2 in batch if (a := self.model.item(k1)) is not None
                     and (b := self.model.item(k2)) is not None]
            self._pano_pending.update(batch)
            self._pano_batches[f"{batch[0][0]}|{batch[0][1]}"] = batch
            self.jobs.submit(("pano", f"{batch[0][0]}|{batch[0][1]}"), Priority.ANALYSIS,
                             lambda pairs=pairs: (gen, self.decode_pool.run(panorama_pair_task, pairs, folder,
                                                                            cache_dir)))

    def _on_pano_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        batch = self._pano_batches.pop(str(key[1]), [])
        if isinstance(result, Exception):
            for a, b in batch:  # unreadable: an uncertain step, not retried in this session
                self.pano_pairs[(a, b)] = PanoPair(a, b, "", "", 0.0, 0.0, 0.0)
        else:
            gen, rows = result
            if gen != self._generation:
                return
            for row in rows:
                pp = PanoPair(*row)
                self.pano_pairs[(pp.a, pp.b)] = pp
                if pp.peak > 0:
                    self._pano_buffer.append(pp)
        self._pano_pending.difference_update(batch)
        if self._pano_pending:
            return
        rows_to_save, self._pano_buffer = self._pano_buffer, []
        if rows_to_save and self.session is not None and not self.store.read_only:
            self._persist_queue.submit(self.store.save_pano_pairs, self.session.folder_path, rows_to_save)
        self.recognise_stacks()

    def _show_stacks(self, stacks: list[Stack]) -> None:
        in_gallery = self.stack.currentIndex() == GALLERY_PAGE
        current = self.gallery.list.current_key()
        order = {k: i for i, k in enumerate(self.model.keys())}
        self.stacks = sorted(stacks, key=lambda st: min(order.get(k, len(order)) for k in st.members))
        self.model.set_stacks(self.stacks)
        self.proxy.refilter()
        if in_gallery and current is not None:
            self._select_key(current)
        self.update_counts()
        self.update_key_hints()
        self.update_sidebar_view()
        self.update_photo_info()

    def _select_key(self, key: str) -> None:
        """Select ``key``, or its stack's cover when the frame is hidden in a closed stack."""
        if self.model.is_hidden_frame(key):
            st = self.model.stack_of(key)
            key = st.cover if st is not None else key
        row = self.proxy.row_of(key)
        if row is not None:
            self.gallery.list.select_row(row)

    def _on_stack_change(self, change: StackChange, written: tuple[Stack, ...], removed: tuple[str, ...]) -> None:
        """Every applied, undone or redone stack edit (history callback)."""
        by_id = {st.id: st for st in self.stacks}
        dismissed_sets = {frozenset(m) for m in change.dismissed}
        for sid in removed:
            st = by_id.pop(sid, None)
            if st is not None and frozenset(st.members) in dismissed_sets:
                self.dismissed.add(frozenset(st.members))
        for st in written:
            by_id[st.id] = st
            self.dismissed.discard(frozenset(st.members))
        self._show_stacks(list(by_id.values()))
        if self.grouping is not None:
            self.request_regroup(immediate=True)

    def current_stack(self) -> Stack | None:
        key = self.loupe_key() if self.stack.currentIndex() == LOUPE_PAGE else self.gallery.list.current_key()
        return self.model.stack_of(key) if key else None

    def _open_stack_here(self) -> Stack | None:
        st = self.current_stack() if self.stack.currentIndex() == GALLERY_PAGE else None
        return st if st is not None and st.id in self.model.open_stacks else None

    def _stack_title(self, st: Stack) -> str:
        it = self.model.item(st.cover)
        return stack_name(st.kind, it.shot if it is not None else None)

    def _stack_frame_label(self, key: str) -> str | None:
        st = self.model.stack_of(key)
        if st is None:
            return None
        return f"{self._stack_title(st)} · frame {st.members.index(key) + 1} of {len(st.members)}"

    def toggle_stack(self) -> None:
        st = self.current_stack()
        if st is None:
            self.notify("This photo is not part of a stack", 2000)
        elif st.id in self.model.open_stacks:
            self.close_stack(st)
        else:
            self.open_stack(st)

    def open_stack(self, st: Stack) -> None:
        """Show the stack's frames in place (FR-009); the selection stays on the cover."""
        current = self.gallery.list.current_key() or st.cover
        self.model.open_stacks.add(st.id)
        self.proxy.refilter()
        self.rejects.recompute()
        self.model.refresh(st.members)
        self._select_key(current)
        close = self.registry.action("stack.toggle").shortcut_label()
        self.notify(f"{self._stack_title(st)} opened · {len(st.members)} frames ({close} closes)", 2500)
        self.update_key_hints()
        self.update_sidebar_view()

    def close_stack(self, st: Stack) -> None:
        self.model.open_stacks.discard(st.id)
        self.proxy.refilter()
        self.rejects.recompute()
        self.model.refresh(st.members)
        self._select_key(st.cover)
        self.update_key_hints()
        self.update_sidebar_view()

    def _apply_stack_change(self, change: StackChange | None, message: str) -> bool:
        if change is None or self.history is None:
            return False
        self.history.apply_stacks(change)
        undo = self.registry.action("edit.undo").shortcut_label()
        self.notify(f"{message} ({undo} undoes)", 2500)
        return True

    def set_stack_cover(self) -> None:
        st = self.current_stack()
        key = self.loupe_key() if self.stack.currentIndex() == LOUPE_PAGE else self.gallery.list.current_key()
        if st is None or key is None:
            self.notify("This photo is not part of a stack", 2000)
            return
        if st.cover == key:
            self.notify("This frame is already the stack's cover", 2000)
            return
        self._apply_stack_change(stack_edits.set_cover(st, key), "Cover changed")

    def make_stack(self) -> None:
        """T: one stack of the selected photos; selected stacks are merged (whole) into it."""
        if self.session is None:
            return
        keys = [k for k in self.gallery.list.selected_keys() if self.model.item(k) is not None]
        involved = {st.id for k in keys if (st := self.model.stack_of(k)) is not None}
        members = set(keys) | {m for st in self.stacks if st.id in involved for m in st.members}
        if len(members) < 2 or (len(involved) == 1 and members == set(next(
                st.members for st in self.stacks if st.id in involved))):
            self.notify("Select two or more photos (or stacks) to stack them", 2500)
            return
        fkey = SessionStore.key(self.session.folder_path)
        shots = {k: it.shot for k in members if (it := self.model.item(k)) is not None}
        change = stack_edits.create(keys, self.stacks, self.model.keys(), folder=fkey, shots=shots)
        self._apply_stack_change(change, f"Stack of {len(members)} photos made")

    def take_out_of_stack(self) -> None:
        keys = self.gallery.list.selected_keys()
        by_stack: dict[str, list[str]] = {}
        for k in keys:
            st = self.model.stack_of(k)
            if st is not None and st.id in self.model.open_stacks:
                by_stack.setdefault(st.id, []).append(k)
        if not by_stack:
            self.notify(f"Open a stack ({self.registry.action('stack.toggle').shortcut_label()}) and select "
                        "frames to take out", 3000)
            return
        for sid, ks in by_stack.items():
            self._apply_stack_change(stack_edits.remove(self.model.stacks[sid], ks), "Taken out of the stack")

    def confirm_stack(self) -> None:
        st = self.current_stack()
        if st is None or st.origin is not StackOrigin.SUGGESTED:
            self.notify("No suggested stack here", 2000)
            return
        self._apply_stack_change(stack_edits.confirm(st), f"{self._stack_title(st)} confirmed")

    def dissolve_stack(self) -> None:
        st = self.current_stack()
        if st is None:
            self.notify("This photo is not part of a stack", 2000)
            return
        self.model.open_stacks.discard(st.id)
        self._apply_stack_change(stack_edits.dissolve(st), f"{self._stack_title(st)} dissolved")

    # -- right-click menu ---------------------------------------------------------------------

    def gallery_menu(self) -> QMenu:
        """The gallery's right-click menu: the actions for the selected photos and their group."""
        menu = QMenu(self)
        groups_ok = self.groups_visible and not self.store.read_only and self.grouping is not None
        g = self.current_group() if groups_ok else None
        key = self.gallery.list.current_key()
        n_selected = len(self.gallery.list.selected_keys())
        add = self._menu_add

        add(menu, "loupe.toggle", key is not None, "Open large view")
        add(menu, "compare.open", g is not None, "Compare this group…")
        menu.addSeparator()
        add(menu, "cull.keep", key is not None)
        add(menu, "cull.reject", key is not None)
        add(menu, "cull.clear", key is not None)
        rate = menu.addMenu("Rate")
        for n in range(1, 6):
            add(rate, f"rate.{n}", key is not None)
        add(rate, "rate.0", key is not None)
        menu.addSeparator()
        add(menu, "group.merge_selected", groups_ok and len(self._selected_groups()) > 1)
        add(menu, "group.new_from_selection", groups_ok and n_selected > 0)
        add(menu, "group.merge_next", g is not None)
        add(menu, "group.merge_prev", g is not None)
        add(menu, "group.split", g is not None and key is not None and g.members[0] != key)
        add(menu, "group.move_next", g is not None)
        add(menu, "group.move_prev", g is not None)
        add(menu, "group.rename", g is not None, "Rename group…")
        menu.addSeparator()
        add(menu, "group.reject_rest", g is not None)
        add(menu, "group.reject_all", g is not None)
        # Feature 006: weaker near-duplicates of this group, and the photo's suggestion
        dup_on = g is not None and g.id in self.rejects.dup_groups
        add(menu, "rejects.group_duplicates", g is not None,
            "Stop suggesting weaker duplicates in this group" if dup_on else "Suggest weaker duplicates in this group")
        add(menu, "rejects.group_reject_marked", g is not None and any(k in self.rejects.dup_of for k in g.members))
        suggested = key is not None and (key in self.rejects.entries or key in self.rejects.dup_of)
        add(menu, "rejects.dismiss", suggested)
        add(menu, "rejects.reject_all", any(not e.confirmed for e in self.rejects.entries.values()))
        menu.addSeparator()
        st = self.model.stack_of(key) if key is not None else None
        add(menu, "stack.toggle", st is not None, "Close stack" if st is not None and st.id in self.model.open_stacks
            else "Open stack")
        add(menu, "stack.make", n_selected > 1)
        add(menu, "stack.cover", st is not None and st.id in self.model.open_stacks and st.cover != key)
        add(menu, "stack.take_out", st is not None and st.id in self.model.open_stacks)
        add(menu, "stack.confirm", st is not None and st.origin is StackOrigin.SUGGESTED)
        add(menu, "stack.dissolve", st is not None)
        menu.addSeparator()
        suggested_here = key is not None and any(f.state.value == "SUGGESTED"
                                                 for f in self.people.faces_in_photo(key))
        add(menu, "people.confirm", suggested_here)
        add(menu, "people.reject", suggested_here)
        add(menu, "people.focus", bool(self.people.faces), "People in this folder…")
        menu.addSeparator()
        add(menu, "file.reveal", key is not None)
        add(menu, "file.copy_path", key is not None)
        return menu

    def _menu_add(self, target: QMenu, aid: str, enabled: bool = True, title: str | None = None,
                  run: Callable[[], None] | None = None) -> QAction:
        """A right-click menu entry for a registered action (its key shown on the right); ``run``
        replaces the action's callback where the menu knows its target better."""
        action = self.registry.action(aid)
        label = action.shortcut_label()
        text = title or action.title
        qa = target.addAction(f"{text}\t{label}" if label else text)
        qa.setEnabled(enabled and action.enabled())
        if run is not None:
            qa.triggered.connect(lambda _=False: run())
        else:
            qa.triggered.connect(lambda _=False, a=aid: self.registry.trigger(a))
        return qa

    def people_menu(self) -> QMenu:
        """The People list's right-click menu, for the selected row (context P actions)."""
        menu = QMenu(self)
        sec = self.sidebar.people
        row = sec.current_row()
        ok = row is not None
        add = self._menu_add
        add(menu, "people.filter_this", ok)
        filtering = self.proxy.person_filter is not None
        add(menu, "people.filter_add_all", ok and filtering)
        add(menu, "people.filter_add_any", ok and filtering)
        menu.addSeparator()
        named = row is not None and row.is_person and not is_auto_name(row.title)
        add(menu, "people.name", ok, "Rename…" if named else "Name…")
        n_sel = len(sec.selected_keys())
        if n_sel > 1:
            add(menu, "people.merge_selected", True, f"Merge {n_sel} people into one")
        add(menu, "people.merge_next", ok and row is not None and sec.next_row(row.key) is not None)
        if row is not None:
            key = row.key
            add(menu, "people.confirm_person", row.suggested > 0, run=lambda: self.confirm_person_all(key))
        menu.addSeparator()
        add(menu, "people.ignore", ok, "Forget these faces" if not named else "Ignore these faces")
        menu.addSeparator()
        add(menu, "people.board", True)
        add(menu, "people.library", True)
        return menu

    def show_people_menu(self, global_pos: Any) -> None:
        menu = self.people_menu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(global_pos)

    def show_gallery_menu(self, global_pos: Any) -> None:
        if self.session is None:
            return
        menu = self.gallery_menu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(global_pos)

    def on_group_merge_drop(self, dragged_id: str, target_id: str) -> None:
        """A group dragged by its name onto another group: one merged group (undoable)."""
        if not self._can_edit_groups():
            return
        assert self.grouping is not None
        a, b = self.grouping.by_id(dragged_id), self.grouping.by_id(target_id)
        if a is None or b is None or a.id == b.id:
            return
        name = self.grouping.display_name(b)
        if self.apply_grouping_change(merge(self.grouping, a, b)):
            self.notify(f"Merged into “{name}”", 2500)

    def ask_regroup(self) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, "Regroup folder",
                          "Group this folder automatically again?\n\nAll manual group changes and group names "
                          "are discarded. Marks and ratings stay. You can undo this.", parent=self)
        ok = box.addButton("Regroup", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is ok

    def regroup(self) -> None:
        if not self._can_edit_groups() or not self.ask_regroup():
            return
        assert self.grouping is not None
        descs: dict[str, Descriptor | None] = dict(self.descriptors)
        for it in self.model.items:
            if it.missing:
                descs.setdefault(it.base_key, None)
        self.apply_grouping_change(regroup_all(self.grouping, descs, list(self.stacks), self.subject_signs()))
        self.notify("Folder regrouped", 2000)

    # -- group gallery, rejecting groups, key hints (US7) --------------------------------------

    def toggle_group_gallery(self) -> None:
        self.set_group_gallery(not self.gallery.list.group_rows)

    def set_group_gallery(self, on: bool) -> None:
        """Gallery (fix the groups) ↔ group gallery (a row per group: pick the best of each)."""
        if on and (self.session is None or self.grouping is None):
            self.notify("Groups are not ready yet", 2500)
            return
        if on and self.model.sort_order is not SortOrder.CAPTURE_TIME:
            self.notify("The group gallery needs the capture-time order (View ▸ Sort by capture time)", 3500)
            return
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.close_loupe()
        if not self.store.read_only:
            self.store.set_setting("view.group_gallery", "true" if on else "false")
        self.model.group_rows = on
        self.show_grouping(self.grouping)
        self.gallery.list.set_group_rows(on)
        self._sync_band_titles()
        self.update_sidebar_view()
        self.update_key_hints()
        self.notify("Group gallery: pick the best photo of each group" if on else "Gallery: fix the groups", 2500)

    def _group_header_text(self, group_id: str) -> tuple[str, str]:
        g = self.grouping.by_id(group_id) if self.grouping is not None else None
        if g is None:
            return ("Not grouped yet", "")
        items = [it for k in g.members if (it := self.model.item(k)) is not None]
        kept = sum(1 for it in items if it.mark is Mark.KEEP)
        rejected = sum(1 for it in items if it.mark is Mark.REJECT)
        unmarked = len(items) - kept - rejected
        n = len(items)
        detail = f"{n} photo{'s' if n != 1 else ''}   ✓ {kept}   ✕ {rejected}   ○ {unmarked}"
        return self.grouping.display_name(g), detail  # type: ignore[union-attr]

    def _group_header_buttons(self) -> list[tuple[str, str]]:
        label = lambda aid: self.registry.action(aid).chords[0].label()  # noqa: E731
        return [("compare", f"Compare  {label('compare.open')}"),
                ("reject_rest", f"Reject unmarked  {label('group.reject_rest')}"),
                ("reject_all", f"Reject group  {label('group.reject_all')}")]

    def on_group_header_action(self, group_id: str, action: str) -> None:
        if action == "compare":
            self.open_compare()
        elif action in ("reject_rest", "reject_all"):
            self.reject_group(unmarked_only=action == "reject_rest", group_id=group_id)
        self.focus_main_view()

    def reject_group(self, unmarked_only: bool, group_id: str | None = None) -> None:
        """Reject the group's unmarked photos (Shift+X) or all of them (Mod+Shift+X); undoable."""
        if self.session is None or self.history is None or self.grouping is None:
            return
        g = self.grouping.by_id(group_id) if group_id else self.current_group()
        if g is None:
            self.notify("No group here", 2000)
            return
        items = [it for k in g.members if (it := self.model.item(k)) is not None]
        keys = [it.base_key for it in items
                if (it.mark is Mark.NONE if unmarked_only else it.mark is not Mark.REJECT)]
        if not keys:
            self.notify("No unmarked photo left in this group" if unmarked_only else "The group is already rejected",
                        2500)
            return
        lst = self.gallery.list
        current = lst.current_key()
        base_row = self.proxy.row_of(current) if current else None
        self.history.apply(mark_change(self.session, keys, Mark.REJECT))
        undo = self.registry.action("edit.undo").shortcut_label()
        n = len(keys)
        self.notify(f"Rejected {n} photo{'s' if n != 1 else ''} of “{self.grouping.display_name(g)}” ({undo} undoes)",
                    3500)
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()
            return
        self.after_decision(keys, base_row, advance=False)
        if lst.group_rows and self.store.get_bool("auto_advance"):
            self.group_step(+1)  # done with this group: on to the next one

    @property
    def key_hints_on(self) -> bool:
        return self.store.get_bool("view.key_hints")

    def toggle_key_hints(self) -> None:
        if not self.store.read_only:
            self.store.set_setting("view.key_hints", "false" if self.key_hints_on else "true")
        self.update_key_hints()

    def update_key_hints(self) -> None:
        page = self.stack.currentIndex()
        situation = {LOUPE_PAGE: "loupe", COMPARE_PAGE: "compare"}.get(page, "")
        if page == GALLERY_PAGE:
            situation = "groups" if self.gallery.list.group_rows else "gallery"
            st = self.current_stack()
            if st is not None and st.id in self.model.open_stacks:
                situation = "stack_open"
            elif st is not None:
                situation = "stack_suggested" if st.origin is StackOrigin.SUGGESTED else "stack_closed"
        if page in (GALLERY_PAGE, LOUPE_PAGE):  # feature 006: a suggested photo
            cur = self.loupe.key if page == LOUPE_PAGE else self.gallery.list.current_key()
            if cur is not None and (cur in self.rejects.entries or cur in self.rejects.dup_of):
                situation = "suggested"
        if self.sidebar.people.has_focus_within():
            situation = "people"
        if not self.key_hints_on or not situation:
            self.key_hints.hide()
            return
        self.key_hints.show_for(situation)

    def _group_id(self, key: str) -> str | None:
        info = self.model.group_info(key)
        return info.group_id if info is not None else None

    def group_step(self, direction: int) -> None:
        """First photo of the next / previous group (or of the current one), within the filter."""
        if self.session is None or self.proxy.rowCount() == 0:
            return
        if not self.groups_visible:
            self.notify("Groups are hidden", 2500)
            return
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        cur = self.loupe.key if in_loupe else self.gallery.list.current_key()
        row = self.proxy.row_of(cur) if cur else None
        keys = self.proxy.visible_keys()
        if row is None:
            row = 0
        gid = self._group_id(keys[row])
        target: int | None = None
        if direction > 0:
            target = next((r for r in range(row + 1, len(keys)) if self._group_id(keys[r]) != gid), None)
            if target is None:
                self.notify("This is the last group", 2000)
                return
        else:
            start = row
            while start > 0 and self._group_id(keys[start - 1]) == gid:
                start -= 1
            if start < row:
                target = start
            elif start == 0:
                self.notify("This is the first group", 2000)
                return
            else:
                prev = self._group_id(keys[start - 1])
                target = start - 1
                while target > 0 and self._group_id(keys[target - 1]) == prev:
                    target -= 1
        if in_loupe:
            self._loupe_row = target
            self.show_in_loupe(keys[target])
        else:
            self.gallery.list.select_row(target)

    def after_metadata_pass(self) -> None:
        self._maybe_offer_restore()

    # -- moved-folder restore (FR-017b/c) -------------------------------------------------

    def _maybe_offer_restore(self) -> None:
        session = self.session
        if session is None or self.restore_banner is not None or self.store.read_only:
            return
        if session.restore_decision is not RestoreDecision.NONE:
            return
        if any(it.mark is not Mark.NONE or it.rating for it in session.items):
            return  # the user already culled here; never offer to overwrite
        gen = self._generation
        items = list(session.items)
        folder = session.folder_path
        store = self.store
        run_in_thread(self.bridge, lambda: store.find_session_match(folder, items),
                      lambda res: self._on_session_match(gen, res))

    def _on_session_match(self, gen: int, result: object) -> None:
        if gen != self._generation or self.session is None or not isinstance(result, SessionMatch):
            return
        banner = RestoreBanner(result, len([i for i in self.session.items if not i.missing]))
        banner.restore_requested.connect(self.restore_earlier)
        banner.fresh_requested.connect(self.restore_decline)
        banner.dismissed.connect(self.restore_dismiss)
        self.banner_slot.addWidget(banner)
        banner.show()  # the layout would only show it on a later pass; Mod+R must work at once
        self.restore_banner = banner

    def _banner_shown(self) -> bool:
        return self.restore_banner is not None and self.restore_banner.isVisible()

    def _close_restore_banner(self) -> None:
        if self.restore_banner is not None:
            self.restore_banner.hide()
            self.restore_banner.deleteLater()
            self.restore_banner = None
            self.focus_main_view()

    def restore_earlier(self) -> None:
        if self.restore_banner is None or self.session is None or self.history is None:
            return
        match = self.restore_banner.match
        change = self.store.apply_restore(self.session.folder_path, match)
        self.session.restored_from = match.source_folder
        self.history.record(change)
        self._close_restore_banner()
        self.notify(f"Restored marks and ratings for {len(change.item_keys)} photos "
                    f"(undo with {self.registry.action('edit.undo').shortcut_label()})", 6000)

    def restore_decline(self) -> None:
        if self.restore_banner is None or self.session is None:
            return
        self.store.set_restore_decision(self.session.folder_path, RestoreDecision.DECLINED)
        self.session.restore_decision = RestoreDecision.DECLINED
        self._close_restore_banner()

    def restore_dismiss(self) -> None:
        self._close_restore_banner()

    # -- decisions (US2) -----------------------------------------------------------------

    def decision_targets(self) -> list[str]:
        if self.stack.currentIndex() == LOUPE_PAGE:
            key = self.loupe_key()
            return self.expand_closed_stacks([key]) if key else []
        keys = self.gallery.list.selected_keys()
        if not keys:
            cur = self.gallery.list.current_key()
            keys = [cur] if cur else []
        return self.expand_closed_stacks(keys)

    def expand_closed_stacks(self, keys: list[str]) -> list[str]:
        """A closed stack's tile stands for all its frames (feature 004, FR-010)."""
        out: dict[str, None] = {}
        for k in keys:
            st = self.model.stack_of(k)
            if st is not None and st.id not in self.model.open_stacks:
                out.update(dict.fromkeys(st.members))
            else:
                out[k] = None
        return list(out)

    def loupe_key(self) -> str | None:
        return self.loupe.key

    def set_mark(self, mark: Mark) -> None:
        if self.session is None or self.history is None:
            return
        keys = [k for k in self.decision_targets() if self.model.item(k) is not None]
        if not keys:
            return
        lst = self.gallery.list
        current = lst.current_key()
        base_row = self.proxy.row_of(current) if current else None
        was_section = current is not None and self.model.in_section(current)
        suggestion = self.rejects.mark_change(keys, mark)  # feature 006: answers a suggestion too
        if suggestion is not None:
            self.history.apply_suggestions(suggestion)
        else:
            self.history.apply(mark_change(self.session, keys, mark))
        self._decision_feedback({Mark.KEEP: "✓ Kept", Mark.REJECT: "✕ Rejected"}.get(mark, "Mark cleared"))
        advance = mark is not Mark.NONE and self.store.get_bool("auto_advance")
        if was_section and current is not None and not self.model.in_section(current):
            self._next_in_section(base_row)  # taken back: carry on with the section (T026)
            return
        self.after_decision(keys, base_row, advance)

    def after_decision(self, keys: list[str], base_row: int | None, advance: bool) -> None:
        """Keep the selection sensible after a decision (filters, auto-advance)."""
        if self.stack.currentIndex() == LOUPE_PAGE:
            if advance:
                self.loupe_step(+1)
            return
        lst = self.gallery.list
        current = lst.current_key()
        if self.proxy.active:
            self.proxy.refilter()
        if base_row is None:
            return
        still_visible = current is not None and self.proxy.row_of(current) is not None
        if advance:
            row = (self.proxy.row_of(current) + 1) if still_visible and current else base_row
        elif not still_visible:
            row = base_row
        else:
            return
        row = min(row, self.proxy.rowCount() - 1)
        if row >= 0:
            lst.select_row(row)

    # -- large view (US3) ------------------------------------------------------------------

    def toggle_loupe(self) -> None:
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.close_loupe()
            return
        if self.registry.last_chord == chord("Enter"):  # Enter on a closed stack opens it (FR-009)
            st = self.current_stack()
            if st is not None and st.id not in self.model.open_stacks:
                self.open_stack(st)
                return
        self.open_loupe()

    def open_loupe(self) -> None:
        key = self.gallery.list.current_key()
        if key is None or self.session is None:
            return
        self._loupe_row = self.proxy.row_of(key) or 0
        self.stack.setCurrentIndex(LOUPE_PAGE)
        self.loupe.setFocus()
        self.show_in_loupe(key)

    def close_loupe(self) -> None:
        if self.stack.currentIndex() != LOUPE_PAGE:
            return
        self._cancel_develop()
        key = self.loupe.key
        self.previews.set_viewer(None, False)
        self.jobs.cancel_where(lambda k: isinstance(k, tuple) and k[0] == "preview" and k[2] != THUMB_EDGE)
        self.stack.setCurrentIndex(GALLERY_PAGE)
        if self.proxy.active:
            self.proxy.refilter()
        row = self.proxy.row_of(key) if key else None
        if row is None:
            row = min(self._loupe_row, self.proxy.rowCount() - 1)
        if row is not None and row >= 0:
            self.gallery.list.select_row(row)
        self.update_sidebar_view()
        self.update_photo_info()
        self.gallery.list.setFocus()

    def loupe_step(self, delta: int) -> None:
        if self.stack.currentIndex() != LOUPE_PAGE or self.proxy.rowCount() == 0:
            return
        cur = self.loupe.key
        row = self.proxy.row_of(cur) if cur else None
        if row is None:  # the current item was filtered out (e.g. just marked)
            row = self._loupe_row - (1 if delta > 0 else 0)
        new = max(0, min(self.proxy.rowCount() - 1, row + delta))
        key = self.proxy.key_at(new)
        if key is not None and (key != cur or row != new):
            self._loupe_row = new
            self.show_in_loupe(key)

    def jump_unmarked(self, direction: int) -> None:
        """Next / previous photo without a mark, within the filter, wrapping (FR-020, FR-021)."""
        if self.session is None or self.proxy.rowCount() == 0:
            return
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        start = self.proxy.row_of(current) if current else None
        marks = []
        for row in range(self.proxy.rowCount()):
            it = self.model.item(self.proxy.key_at(row) or "")
            marks.append(it.mark if it is not None else Mark.KEEP)
        row = find_unmarked(marks, -1 if start is None else start, 1 if direction > 0 else -1)
        if row is None or row == start:
            self.notify("No unmarked photos left" + (" in this filter" if self.proxy.active else ""), 3000)
            return
        if in_loupe:
            key = self.proxy.key_at(row)
            if key is not None:
                self._loupe_row = row
                self.show_in_loupe(key)
        else:
            self.gallery.list.select_row(row)

    def loupe_jump(self, row: int) -> None:
        if self.proxy.rowCount() == 0:
            return
        row = self.proxy.rowCount() - 1 if row < 0 else row
        key = self.proxy.key_at(row)
        if key is not None:
            self._loupe_row = row
            self.show_in_loupe(key)

    def show_in_loupe(self, key: str) -> None:
        it = self.model.item(key)
        if it is None:
            return
        if self.loupe.key != key:
            self._cancel_develop()
        img, quality, full_flag = self._best_loupe_image(key)
        self.loupe.show_item(it, img, quality)
        if quality == QUALITY_FULL:
            self.loupe.offer_image(key, img, QUALITY_FULL, full_flag)  # type: ignore[arg-type]
        if it.preview_state in (PreviewState.ERROR, PreviewState.NO_PREVIEW) and img is None:
            self.loupe.set_message("No preview in this RAW file" if it.preview_state is PreviewState.NO_PREVIEW
                                   else "This file cannot be read")
        self._last_zoomed = self.loupe.zoomed
        self._prefetch_viewer()
        self._maybe_develop()
        self.update_sidebar_view()
        self.update_photo_info()

    def _best_loupe_image(self, key: str) -> tuple[QImage | None, int, bool | None]:
        if self.loupe.zoomed and key in self.full_cache:
            img, flag = self.full_cache[key]
            return img, QUALITY_FULL, flag
        screen = self.screen_cache.get(key)
        if screen is not None:
            return screen[0], QUALITY_SCREEN, None
        thumb = self.model.thumbs.get(key)
        if thumb is not None:
            return thumb, QUALITY_THUMB, None
        return None, 0, None

    def _neighbour_keys(self, radius: int) -> list[str]:
        cur = self.loupe.key
        row = self.proxy.row_of(cur) if cur else None
        if row is None:
            return []
        keys = []
        for d in range(1, radius + 1):
            for r in (row + d, row - d):
                k = self.proxy.key_at(r) if 0 <= r < self.proxy.rowCount() else None
                if k:
                    keys.append(k)
        return keys

    def _prefetch_viewer(self) -> None:
        """Current item and ±2 at screen size; when zoomed, current ±1 also at full size (R6)."""
        cur = self.loupe.key
        if cur is None:
            return
        zoomed = self.loupe.zoomed
        self.previews.set_viewer(cur, zoomed)
        wanted: set[tuple[str, int | None]] = set()

        def want(key: str, edge: int | None, prio: Priority) -> None:
            wanted.add((key, edge))
            have = (key in self.full_cache) if edge is None else (key in self.screen_cache)
            if not have:
                self.previews.request(key, edge, prio)

        want(cur, PREVIEW_EDGE_SCREEN, Priority.VIEWER_CURRENT)
        if self.loupe.show_mask:  # feature 006: the mask of the photo and its neighbours
            for i, k in enumerate([cur, *self._neighbour_keys(2)]):
                self._request_mask(k, Priority.VIEWER_CURRENT if i == 0 else Priority.VIEWER_NEIGHBOUR)
        if zoomed:
            want(cur, None, Priority.VIEWER_CURRENT)
        near = self._neighbour_keys(2)
        for k in near:
            want(k, PREVIEW_EDGE_SCREEN, Priority.VIEWER_NEIGHBOUR)
        if zoomed:
            for k in near[:2]:
                want(k, None, Priority.VIEWER_NEIGHBOUR)
        self.jobs.cancel_where(
            lambda k: isinstance(k, tuple) and k[0] == "preview" and k[2] != THUMB_EDGE
            and (k[1], k[2]) not in wanted
        )

    def on_preview_loaded(self, key: str, max_edge: int | None, state: PreviewState,
                          img: QImage | None, info: object) -> None:
        if img is not None and self.compare.session is not None:
            quality = QUALITY_THUMB if max_edge == THUMB_EDGE else QUALITY_FULL if max_edge is None else QUALITY_SCREEN
            self.compare.offer_image(key, img, quality)
        is_full = bool(getattr(info, "is_full_resolution", True))
        if img is None:
            if key == self.loupe.key and self.loupe.image is None:
                self.loupe.set_message("No preview in this RAW file" if state is PreviewState.NO_PREVIEW
                                       else "This file cannot be read")
                self._maybe_develop(no_preview=True)
            return
        if max_edge == THUMB_EDGE:
            if key == self.loupe.key:
                self.loupe.offer_image(key, img, QUALITY_THUMB)
            return
        if max_edge is None:
            self.full_cache[key] = (img, is_full)
            self.full_cache.move_to_end(key)
            while len(self.full_cache) > 3:
                oldest = next(iter(self.full_cache))
                if oldest == self.loupe.key and len(self.full_cache) > 1:
                    self.full_cache.move_to_end(oldest)
                    oldest = next(iter(self.full_cache))
                self.full_cache.pop(oldest)
            if key == self.loupe.key and self.loupe.zoomed:
                self.loupe.offer_image(key, img, QUALITY_FULL, is_full)
                self._maybe_develop()
            if self._desc_deferred and not self._viewer_waiting():
                self._resume_analysis()
            return
        self.screen_cache.put(key, (img, is_full))
        if key == self.loupe.key:
            self.loupe.offer_image(key, img, QUALITY_SCREEN)
        if self._desc_deferred and not self._viewer_waiting():
            self._resume_analysis()

    # -- comparison (US3) -------------------------------------------------------------------

    def open_compare(self) -> None:
        """Compare the current group's candidates (research G9) in the 2×2 grid."""
        if self.session is None or self.grouping is None:
            self.notify("Groups are not ready yet", 2500)
            return
        page = self.stack.currentIndex()
        key = self.loupe.key if page == LOUPE_PAGE else self.gallery.list.current_key()
        g = self.grouping.find(key) if key else None
        if key is None or g is None:
            return
        open_stack = self._open_stack_here()
        if open_stack is not None:  # inside an open stack: compare its frames (FR-012a)
            items = {k: it for k in open_stack.members if (it := self.model.item(k)) is not None}
            source, candidates = ComparisonSession.pick(open_stack.members, items, [], 1, Source.ALL)
            title = self._stack_title(open_stack)
        else:
            # A closed stack is one candidate, shown by its cover (FR-012a).
            selection = [] if page == LOUPE_PAGE else self.gallery.list.selected_keys()
            members = self._compare_units(g.members)
            items = {k: it for k in (*members, *selection) if (it := self.model.item(k)) is not None}
            threshold = max(1, min(5, self.store.get_int("compare.min_rating")))
            source, candidates = ComparisonSession.pick(members, items, selection, threshold)
            title = self.grouping.display_name(g)
        if not candidates:
            self.notify("No photo to compare: every photo of this group is rejected", 3500)
            return
        session = ComparisonSession(g.id, source, max(1, min(5, self.store.get_int("compare.min_rating"))), [])
        session.set_candidates(source, candidates, focus_key=key)
        self._compare_from = page
        self.compare.start(session, title)
        self.stack.setCurrentIndex(COMPARE_PAGE)
        self.compare.setFocus()
        self._feed_compare()
        self.update_sidebar_view()
        self.update_photo_info()

    def _compare_units(self, members: Sequence[str]) -> list[str]:
        """A group's comparison candidates: single photos and closed stacks (by their cover)."""
        return [k for k in members if not self.model.is_hidden_frame(k)]

    def _compare_do(self, fn: Callable[[ComparisonSession], None]) -> None:
        if self.compare.session is not None:
            fn(self.compare.session)
            self.compare.changed()

    def _compare_pointer(self) -> Any:
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QCursor

        p = self.compare.mapFromGlobal(QCursor.pos())
        return QPointF(p) if self.compare.rect().contains(p) else None

    def _on_compare_changed(self) -> None:
        self._feed_compare()
        self.update_sidebar_view()
        self.update_photo_info()

    def _feed_compare(self) -> None:
        """Images for the shown photos (best available now, better ones requested)."""
        s = self.compare.session
        if s is None:
            return
        shown = s.shown()
        following = s.candidates[s.first + 4:s.first + 8]
        zoomed = s.view.scale is not None
        for key in shown + following:
            best = self.full_cache.get(key) if zoomed else None
            if best is not None:
                self.compare.offer_image(key, best[0], QUALITY_FULL)
            screen = self.screen_cache.get(key)
            if screen is not None:
                self.compare.offer_image(key, screen[0], QUALITY_SCREEN)
            thumb = self.model.thumbs.get(key)
            if thumb is not None:
                self.compare.offer_image(key, thumb, QUALITY_THUMB)
            prio = Priority.VIEWER_CURRENT if key in shown else Priority.VIEWER_NEIGHBOUR
            if screen is None:
                self.previews.request(key, PREVIEW_EDGE_SCREEN, prio)
            if zoomed and key in shown and best is None:
                self.previews.request(key, None, prio)

    def _sync_compare(self, change: DecisionChange) -> None:
        """Rejected candidates leave the grid; undone rejections come back at their place."""
        s = self.compare.session
        if s is None:
            return
        changed = False
        for key in change.item_keys:
            it = self.model.item(key)
            if it is None:
                continue
            if it.mark is Mark.REJECT:
                changed |= s.remove(key)
            else:
                changed |= s.restore(key)
        self.compare.changed() if changed else self.compare.update()

    def _compare_mark(self, mark: Mark) -> None:
        s = self.compare.session
        if s is None or self.session is None or self.history is None or s.focus_key is None:
            return
        self.history.apply(mark_change(self.session, self.expand_closed_stacks([s.focus_key]), mark))

    def compare_remove(self) -> None:
        """X: the focused photo is rejected and leaves the grid (spec clarification)."""
        self._compare_mark(Mark.REJECT)

    def _compare_rate(self, rating: int) -> None:
        s = self.compare.session
        if s is None or self.session is None or self.history is None or s.focus_key is None:
            return
        self.history.apply(rating_change(self.session, self.expand_closed_stacks([s.focus_key]), rating))

    def compare_threshold(self, n: int) -> None:
        """Shift+1–5: candidates with at least n stars; Shift+0: all photos of the group."""
        s = self.compare.session
        g = self.grouping.by_id(s.group_id) if s is not None and self.grouping is not None else None
        if s is None or g is None:
            return
        members = self._compare_units(g.members)
        items = {k: it for k in members if (it := self.model.item(k)) is not None}
        source, candidates = ComparisonSession.pick(members, items, [], n, Source.STARS if n else Source.ALL)
        if not candidates:
            self.notify(f"No photo with ≥ {n}★ in this group", 3000)
            return
        s.threshold = n or s.threshold
        s.set_candidates(source, candidates, focus_key=s.focus_key)
        if n and not self.store.read_only:
            self.store.set_setting("compare.min_rating", str(n))
        self.compare.changed()

    def compare_finish(self) -> None:
        """Enter: the remaining candidates are kept (one undoable step), then back (FR-023)."""
        s = self.compare.session
        if s is not None and s.candidates and self.session is not None and self.history is not None:
            n = len(s.candidates)
            self.history.apply(mark_change(self.session, self.expand_closed_stacks(list(s.candidates)), Mark.KEEP))
            self.notify(f"Kept {n} photo{'s' if n != 1 else ''}", 2500)
        self.close_compare()

    def close_compare(self) -> None:
        """Back to the gallery on the focused photo."""
        if self.stack.currentIndex() != COMPARE_PAGE:
            return
        s = self.compare.session
        focus = s.focus_key if s is not None else None
        self.compare.stop()
        self.jobs.cancel_where(lambda k: isinstance(k, tuple) and k[0] == "preview" and k[2] != THUMB_EDGE)
        self.stack.setCurrentIndex(GALLERY_PAGE)
        if self.proxy.active:
            self.proxy.refilter()
            self.update_filter_label()
        row = self.proxy.row_of(focus) if focus else None
        if row is None and self.proxy.rowCount():
            row = 0
        if row is not None:
            self.gallery.list.select_row(row)
        self.gallery.list.setFocus()
        self.update_sidebar_view()
        self.update_photo_info()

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

    # -- recent folders (US5) ------------------------------------------------------------

    def recent_folders(self) -> list[RecentFolder]:
        return recent.parse(self.store.get_setting("recent.folders"))

    def _save_recent(self, entries: list[RecentFolder]) -> None:
        self.store.set_setting("recent.folders", recent.serialise(entries))

    def _remember_recent(self, folder: Path) -> None:
        if not self.store.read_only:
            self._save_recent(recent.add(self.recent_folders(), str(folder), datetime.now(), SessionStore.key))

    def _build_recent_menu(self) -> None:
        """Built when shown, from the stored list only: no disk access (slow drives)."""
        menu = self.recent_menu
        menu.clear()
        entries = self.recent_folders()
        names = [Path(e.path).name or e.path for e in entries]
        for entry, name in zip(entries, names, strict=True):
            text = name if names.count(name) == 1 else f"{name} — {Path(entry.path).parent}"
            act = menu.addAction(text)
            act.setToolTip(entry.path)
            act.setStatusTip(entry.path)
            act.triggered.connect(lambda _=False, p=entry.path: self.open_recent(p))
        if not entries:
            menu.addAction("No recent folders").setEnabled(False)
        menu.addSeparator()
        clear = menu.addAction("Clear list")
        clear.setEnabled(bool(entries))
        clear.triggered.connect(lambda: self._save_recent([]))

    def popup_recent(self) -> None:
        self._build_recent_menu()
        self.recent_menu.popup(self.mapToGlobal(self.rect().center()))

    def open_recent(self, path: str) -> None:
        """Open a recent folder; if it is gone, offer to remove it from the list (FR-024)."""
        folder = Path(path)

        def done(available: object) -> None:
            if self._shut_down:
                return
            if available is True:
                self.open_folder(folder)
            elif self.ask_remove_recent(path):
                self._save_recent(recent.remove(self.recent_folders(), path, SessionStore.key))

        run_in_thread(self.bridge, folder.is_dir, done)

    def ask_remove_recent(self, path: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, "Folder not available",
                          f"The folder is not available:\n{path}\n\nIt may have been moved, renamed or "
                          "be on a drive that is not connected.", parent=self)
        remove_btn = box.addButton("Remove from list", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Keep", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is remove_btn

    def reopen_last_folder(self) -> None:
        """At start (setting "Reopen last folder at start"): open the most recent folder."""
        entries = self.recent_folders()
        if not entries:
            return
        folder = Path(entries[0].path)

        def done(available: object) -> None:
            if self._shut_down or self.session is not None:
                return
            if available is True:
                self.open_folder(folder)
            else:
                self.set_empty_message(f"{self.welcome_text()}\n\nLast folder not available:\n{folder}")

        run_in_thread(self.bridge, folder.is_dir, done)

    # -- information sidebar --------------------------------------------------------------

    @property
    def sidebar_on(self) -> bool:
        return self.store.get_bool("view.sidebar")

    def _save_sidebar_layout(self, sizes: dict[str, int]) -> None:
        if not self.store.read_only:
            self.store.set_setting("view.sidebar_layout", json.dumps(sizes) if sizes else "")

    def toggle_sidebar(self) -> None:
        self.set_sidebar_visible(self.sidebar.isHidden())

    def set_sidebar_visible(self, visible: bool) -> None:
        self.sidebar.setVisible(visible)
        if visible != self.sidebar_on and not self.store.read_only:
            self.store.set_setting("view.sidebar", "true" if visible else "false")
        if visible:
            self.update_sidebar()

    def update_sidebar(self) -> None:
        self.update_counts()
        self.update_filter_label()
        self.update_sidebar_view()
        self.update_photo_info()

    def shown_item(self) -> Item | None:
        """The photo the sidebar describes: the large view's photo, or the gallery's current one."""
        page = self.stack.currentIndex()
        if page == COMPARE_PAGE:
            key = self.compare.session.focus_key if self.compare.session is not None else None
        else:
            key = self.loupe.key if page == LOUPE_PAGE else self.gallery.list.current_key() if page == GALLERY_PAGE else None
        return self.model.item(key) if key else None

    def update_sidebar_view(self) -> None:
        """The view item in the status bar (feature 008; formerly the sidebar's View section)."""
        page = self.stack.currentIndex()
        size = f"{self.gallery.delegate.thumb_size} px"
        if page == LOUPE_PAGE:
            level = "Fit" if self.loupe.state.scale is None else zoom_percent(self.loupe.state.scale)
            self.status.set_view(f"Large view · {level}", gallery=False, short=f"◻  Large view · {level}")
        elif page == GALLERY_PAGE:
            if self.gallery.list.group_rows:
                n = len(self.gallery.list.header_rects())
                self.status.set_view(f"Group gallery · {n} group{'s' if n != 1 else ''} · "
                                     f"{self.proxy.rowCount()} photos", gallery=True, short=f"▤  Groups · {size}")
            else:
                self.status.set_view(f"Gallery · {self.proxy.rowCount()} shown", gallery=True,
                                     short=f"▦  Gallery · {size}")
        elif page == COMPARE_PAGE:
            self.status.set_view(f"Comparison · {self.compare.counter_text()}", gallery=False,
                                 short=f"⊞  Comparison · {self.compare.counter_text()}")
        else:
            self.status.set_view("", gallery=True)

    def update_photo_info(self) -> None:
        """Rebuild the photo section; ask for exposure data it does not have yet.

        Exposure data is never read during a folder load (perf P4): in the gallery it is requested
        once the metadata pass has settled and navigation has paused.
        """
        it = self.shown_item()
        if it is None:
            self.sidebar.set_photo(None)
            self.sidebar.set_histogram(None)
            return
        if self.sidebar.isHidden():
            return
        self._update_histogram(it.base_key)
        self._update_group_section(it)
        self._update_type_section(it)
        self.sidebar.set_subjects(self.subjects.describe(it.base_key))
        self._highlight_people()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self._request_exposure([it.base_key, *self._neighbour_keys(1)])
        elif self.stack.currentIndex() == COMPARE_PAGE:
            self._request_exposure([it.base_key])
        elif self.metadata_settled and it.base_key not in self.exposure_cache:
            self._exposure_timer.start()
        exposure = self.exposure_cache.get(it.base_key)
        loading = "…"
        f = format_exposure(exposure) if exposure is not None else dict.fromkeys(
            ("camera", "lens", "focal_length", "aperture", "shutter", "iso", "bias"), loading)
        when = it.capture_time.strftime("%Y-%m-%d %H:%M:%S") if it.capture_time else "—"
        if it.capture_time_is_fallback and it.capture_time:
            when += " (file time)"
        row = self.proxy.row_of(it.base_key)
        position = f"{row + 1} of {self.proxy.rowCount()}" if row is not None else "—"
        mark = {Mark.KEEP: "Keep", Mark.REJECT: "Reject"}.get(it.mark, "—")
        rating = "★" * it.rating + "☆" * (5 - it.rating) if it.rating else "—"
        self.sidebar.set_photo(InfoPanelContent((
            ("File", " + ".join(fl.name for fl in it.image_files)),
            ("Captured", when),
            ("Camera", f["camera"]),
            ("Lens", f["lens"]),
            ("Focal length", f["focal_length"]),
            ("Aperture", f["aperture"]),
            ("Shutter", f["shutter"]),
            ("ISO", f["iso"]),
            ("Exposure", f["bias"]),
            ("Position", position),
            ("Mark", mark),
            ("Rating", rating),
        )))

    def _update_histogram(self, key: str) -> None:
        """The sidebar histogram from the image already in memory: the large view's preview when
        it shows this photo, else the gallery thumbnail (feature 006 change request)."""
        from laica.ui.histogram import compute

        img = self.loupe.image if (self.stack.currentIndex() == LOUPE_PAGE and self.loupe.key == key) else None
        if img is None or img.isNull():
            img = self.model.thumbs.get(key)
        if img is None or img.isNull():
            self.sidebar.set_histogram(None)
            return
        cache_key = (key, img.cacheKey())
        if self._histogram_key != cache_key:
            self._histogram_key = cache_key
            self._histogram = compute(img)
        self.sidebar.set_histogram(self._histogram)

    def _update_type_section(self, it: Item) -> None:
        """The sidebar's Type section (feature 004, FR-005): description, origin, evidence."""
        if it.shot is None:
            self.sidebar.set_type("Reading …" if not self.metadata_settled else None)
            return
        t = self.model.type_of(it.base_key)
        st = self.model.stack_of(it.base_key)
        origin = ""
        if st is not None:
            origin = {StackOrigin.CAMERA: "Stack from the camera's markings",
                      StackOrigin.SUGGESTED: "Stack suggested by LAICA",
                      StackOrigin.CONFIRMED: "Stack confirmed by you",
                      StackOrigin.USER: "Stack made by you"}[st.origin]
        elif t.label:
            origin = "From the camera's markings"
        self.sidebar.set_type(t.description, origin, it.shot.evidence)

    def _update_group_section(self, it: Item) -> None:
        """The sidebar's Group section (FR-038)."""
        if not self.model.groups_enabled:
            label = self.registry.action("view.groups").shortcut_label()
            self.sidebar.set_group(None, note=f"Groups are off ({label} shows them)")
            return
        if self.model.sort_order is not SortOrder.CAPTURE_TIME:
            self.sidebar.set_group(None, note="Groups are shown when sorted by capture time")
            return
        g = self.grouping.find(it.base_key) if self.grouping is not None else None
        if g is None:
            self.sidebar.set_group(None, note="" if self.grouping_settled else "Finding groups …")
            return
        assert self.grouping is not None
        items = [self.model.item(k) for k in g.members]
        kept = sum(1 for m in items if m is not None and m.mark is Mark.KEEP)
        rejected = sum(1 for m in items if m is not None and m.mark is Mark.REJECT)
        position = f"Photo {g.members.index(it.base_key) + 1} of {len(g.members)}"
        self.sidebar.set_group(self.grouping.display_name(g), position, f"✓ {kept} kept  ·  ✕ {rejected} rejected")

    def _request_selected_exposure(self) -> None:
        if self._shut_down or not self.metadata_settled or self.stack.currentIndex() != GALLERY_PAGE:
            return
        key = self.gallery.list.current_key()
        if key is not None:
            self._request_exposure([key])

    def _request_exposure(self, keys: list[str]) -> None:
        if self.session is None:
            return
        folder, gen = self.session.folder_path, self._generation
        for i, key in enumerate(keys):
            it = self.model.item(key)
            if it is None or it.missing or key in self.exposure_cache:
                continue
            self.exposure_requests += 1
            prio = Priority.VIEWER_CURRENT if i == 0 else Priority.VIEWER_NEIGHBOUR
            self.jobs.submit(("info", key), prio,
                             lambda it=it: (gen, self.decode_pool.run(exposure_task, it, folder)))

    def _on_exposure_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        item_key = str(key[1])
        if isinstance(result, Exception):
            info = ExposureInfo()
        else:
            gen, info = result
            if gen != self._generation:
                return
        self.exposure_cache[item_key] = info
        self.exposure_cache.move_to_end(item_key)
        while len(self.exposure_cache) > EXPOSURE_CACHE_SIZE:
            self.exposure_cache.popitem(last=False)
        it = self.shown_item()
        if it is not None and it.base_key == item_key:
            self.update_photo_info()

    # -- zoom ----------------------------------------------------------------------------

    def zoom_toggle(self) -> None:
        self.loupe.toggle_zoom()

    def zoom_step(self, direction: int) -> None:
        self.loupe.step_zoom(direction)

    def _on_loupe_zoom_changed(self) -> None:
        """Keys, wheel and gestures: switch sources when entering or leaving zoom at once; full
        RAW processing only once zooming pauses."""
        self.update_sidebar_view()
        if self.loupe.zoomed != self._last_zoomed:
            self._last_zoomed = self.loupe.zoomed
            self._after_zoom()
        if self.loupe.zoomed:
            self._develop_timer.start()

    def _after_zoom(self) -> None:
        key = self.loupe.key
        if key is None:
            return
        if self.loupe.zoomed and key in self.full_cache:
            img, flag = self.full_cache[key]
            self.loupe.offer_image(key, img, QUALITY_FULL, flag)
        self._prefetch_viewer()

    # -- optional full RAW processing (FR-010d) --------------------------------------------

    @property
    def raw_developer(self) -> RawDeveloper:
        if self._raw_dev is None:
            self._raw_dev = RawDeveloper()
        return self._raw_dev

    def _maybe_develop(self, no_preview: bool = False) -> None:
        if self._shut_down:
            return
        it = self.model.item(self.loupe.key) if self.loupe.key else None
        if it is None or self.session is None or not it.raw_files or it.missing:
            return
        if not self.store.get_bool("full_raw_zoom"):
            return
        if self.loupe.state.develop_state in (DevelopState.RUNNING, DevelopState.READY):
            return
        needs = no_preview or (
            self.loupe.zoomed and self.loupe.full_preview_known and not self.loupe.state.source_is_full_resolution
            and self.loupe.needs_more_pixels()
        )
        if not needs:
            return
        key = it.base_key
        self.loupe.set_develop_state(DevelopState.RUNNING)
        path = self.session.folder_path / it.raw_files[0].name
        self.raw_developer.request(key, path, lambda res: self.bridge.post(self._on_developed, res))

    def _on_developed(self, res: DevelopResult) -> None:
        if res.key != self.loupe.key:
            return
        if res.image is None:
            self.loupe.set_develop_state(DevelopState.FAILED)
            return
        self.loupe.offer_image(res.key, pil_to_qimage(res.image), QUALITY_DEVELOPED, True)

    def _cancel_develop(self) -> None:
        if self._raw_dev is not None and self._raw_dev.busy:
            self._raw_dev.cancel()
        if self.loupe.state.develop_state is DevelopState.RUNNING:
            self.loupe.set_develop_state(DevelopState.IDLE)

    # -- settings ------------------------------------------------------------------------

    def open_settings(self) -> None:
        from laica.ui.settings_dialog import SettingsDialog

        dialog = SettingsDialog(self, self.store, on_reset=self.reset_all_settings,
                                faces_enabled=lambda: self.people.store.enabled,
                                on_toggle_faces=self.toggle_faces_enabled,
                                on_clear_people=self.clear_all_people,
                                on_shortcuts=self.open_shortcut_reference,
                                on_suggestions=self.suggestion_settings_changed,
                                on_subjects=self.set_subjects_enabled)
        self.registry.attach(dialog)
        dialog.exec()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self._maybe_develop()
            self.loupe.setFocus()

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

    # -- filters (FR-019) ------------------------------------------------------------------

    def set_mark_filter(self, mark: Mark | None) -> None:
        self._apply_filter(lambda: self.proxy.set_mark_filter(mark))

    def set_min_rating(self, rating: int) -> None:
        self._apply_filter(lambda: self.proxy.set_min_rating(rating))

    def set_unrated_only(self, on: bool) -> None:
        self._apply_filter(lambda: self.proxy.set_unrated_only(on))

    def set_type_filter(self, name: str | None) -> None:
        """Mod+5…Mod+8 (feature 004, FR-019): composites / brackets / panoramas / plain photos;
        the same key (or chip) again switches the type filter off."""
        if name == self.proxy.type_filter:
            name = None
        self._apply_filter(lambda: self.proxy.set_type_filter(name))

    def jump_stack(self, step: int) -> None:
        """Alt+Shift+Down / Up (FR-020): the next / previous stack in gallery order."""
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        row = self.proxy.row_of(current) if current else None
        here = self.model.stack_of(current) if current else None
        rows = range((row if row is not None else -1) + step, self.proxy.rowCount() if step > 0 else -1, step)
        for r in rows:
            key = self.proxy.key_at(r)
            st = self.model.stack_of(key) if key else None
            if st is not None and (here is None or st.id != here.id):
                if step < 0:  # land on the stack's first shown frame
                    while r > 0 and (k := self.proxy.key_at(r - 1)) and self.model.stack_of(k) is st:
                        r -= 1
                if in_loupe:
                    self._loupe_row = r
                    key = self.proxy.key_at(r)
                    if key:
                        self.show_in_loupe(key)
                else:
                    self.gallery.list.select_row(r)
                return
        self.notify("No next stack" if step > 0 else "No previous stack", 2000)

    def clear_filters(self) -> None:
        if not self.proxy.active:
            st = self._open_stack_here()
            if st is not None:  # Escape without a filter closes the open stack
                self.close_stack(st)
            return
        self._apply_filter(self.proxy.clear_filters)

    def on_filter_chip(self, name: str) -> None:
        """A sidebar filter chip (FR-040): the same as its key; an active chip switches off."""
        marks = {"Kept": ("filter.mark_kept", Mark.KEEP), "Rejected": ("filter.mark_rejected", Mark.REJECT),
                 "Unmarked": ("filter.mark_unmarked", Mark.NONE)}
        if name == "Clear":
            self.registry.trigger("filter.clear")
        elif name in marks:
            action, mark = marks[name]
            self.registry.trigger("filter.mark_all" if self.proxy.mark_filter is mark else action)
        elif name == "Unrated":
            if self.proxy.unrated_only:
                self.set_unrated_only(False)
            else:
                self.registry.trigger("filter.unrated")
        elif name.startswith("★"):
            n = int(name[1:])
            self.registry.trigger("filter.min_0" if self.proxy.min_rating == n else f"filter.min_{n}")
        elif name in TYPE_FILTER_BY_CHIP:
            self.set_type_filter(TYPE_FILTER_BY_CHIP[name])
        elif name == "Suggested":
            self.toggle_suggested_filter()
        self.focus_main_view()

    def _apply_filter(self, change: Callable[[], None]) -> None:
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        change()
        self.update_filter_label()
        if in_loupe:
            row = self.proxy.row_of(current) if current else None
            if row is not None:
                self._loupe_row = row
            self._prefetch_viewer()
            self.update_sidebar_view()
            self.update_photo_info()
            return
        row = self.proxy.row_of(current) if current else None
        if row is None and self.proxy.rowCount():
            row = 0
        if row is not None:
            self.gallery.list.select_row(row)
        self._on_visible_changed()

    def update_filter_label(self) -> None:
        """The active filter, in the status bar's filter item (FR-019; feature 008)."""
        parts = []
        names = {Mark.KEEP: "Kept", Mark.REJECT: "Rejected", Mark.NONE: "Unmarked"}
        if self.proxy.mark_filter is not None:
            parts.append(names[self.proxy.mark_filter])
        if self.proxy.min_rating:
            parts.append(f"≥ {self.proxy.min_rating}★")
        if self.proxy.unrated_only:
            parts.append("Unrated")
        if self.proxy.type_filter is not None:
            parts.append(TYPE_FILTERS[self.proxy.type_filter])
        pf = self.proxy.person_filter
        if pf is not None:
            joiner = " and " if pf.mode is FilterMode.ALL else " or "
            parts.append(joiner.join(self.filter_label(k) for k in sorted(pf.ids, key=self.filter_label)))
        chips = []
        if self.proxy.mark_filter is not None:
            chips.append(names[self.proxy.mark_filter])
        if self.proxy.unrated_only:
            chips.append("Unrated")
        if self.proxy.min_rating:
            chips.append(f"★{self.proxy.min_rating}")
        if self.proxy.type_filter is not None:
            chips.append(TYPE_CHIPS_BY_FILTER[self.proxy.type_filter])
        if self.proxy.suggested_only:
            parts.append("Suggested to remove")
            chips.append("Suggested")
        if parts:
            self.status.set_filter(f"{' · '.join(parts)}\n{self.proxy.rowCount()} shown · Esc clears", tuple(chips),
                                   short=" · ".join(parts))
        else:
            self.status.set_filter(None)
        self.update_sidebar_view()

    def toggle_auto_advance(self) -> None:
        value = not self.store.get_bool("auto_advance")
        self.store.set_setting("auto_advance", "true" if value else "false")
        self.notify(f"Auto-advance {'on' if value else 'off'}", 3000)

    def undo(self) -> None:
        if self.history is None:
            return
        change = self.history.undo()
        if change is not None:
            self._reveal(change)
            self.notify(f"Undone: {self._describe(change)}", 3000)
            if self._board_dialog is not None:  # the status bar is behind the board
                self._board_dialog.last_report = f"Undone: {self._describe(change)}"
                self._board_dialog.report.setText(self._board_dialog.last_report)

    def redo(self) -> None:
        if self.history is None:
            return
        change = self.history.redo()
        if change is not None:
            self._reveal(change)
            self.notify(f"Redone: {self._describe(change)}", 3000)
            if self._board_dialog is not None:  # the status bar is behind the board
                self._board_dialog.last_report = f"Redone: {self._describe(change)}"
                self._board_dialog.report.setText(self._board_dialog.last_report)

    @staticmethod
    def _describe(change: DecisionChange | GroupingChange | StackChange | PeopleChange | SuggestionChange) -> str:
        if isinstance(change, GroupingChange | StackChange | PeopleChange | SuggestionChange):
            return change.label.lower()
        n = len(change.item_keys)
        what = {"mark": "mark", "rating": "rating", "restore": "restore"}[change.kind.value]
        return f"{what} on {n} photo{'s' if n != 1 else ''}"

    def _reveal(self, change: DecisionChange | GroupingChange | StackChange | PeopleChange | SuggestionChange) -> None:
        if isinstance(change, GroupingChange | StackChange | PeopleChange | SuggestionChange):
            return  # the selection stays where the user is
        if self.stack.currentIndex() in (LOUPE_PAGE, COMPARE_PAGE) or not change.item_keys:
            return
        if self.proxy.active:
            self.proxy.refilter()
        rows = [r for r in (self.proxy.row_of(k) for k in change.item_keys) if r is not None]
        if rows:
            self.gallery.list.select_row(min(rows))
            from PySide6.QtCore import QItemSelectionModel

            sm = self.gallery.list.selectionModel()
            for r in rows[1:]:
                sm.select(self.proxy.index(r, 0), QItemSelectionModel.SelectionFlag.Select)

    def _on_history_change(self, change: DecisionChange) -> None:
        self.rejects.recompute()  # feature 006: decisions decide who is in the section
        self.model.refresh(change.item_keys)
        self.update_counts()
        if self.proxy.active:
            self.update_filter_label()
        self.on_decisions_changed(change)

    def on_decisions_changed(self, change: DecisionChange) -> None:
        if self.gallery.list.group_rows:
            self.gallery.list.viewport().update()  # header counts
        if self.stack.currentIndex() == COMPARE_PAGE:
            self._sync_compare(change)
        self.update_photo_info()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()

    # -- finalize (US5) ------------------------------------------------------------------

    def open_finalize(self) -> None:
        if self.session is None or self.history is None or self.store.read_only:
            return
        from laica.core.finalize import system_trash
        from laica.ui.finalize_dialog import FinalizeDialog

        dialog = FinalizeDialog(
            self, self.session, self.history, self.trash_factory or system_trash,
            lambda key: self.model.thumbs.get(key), self.bridge, self._stack_frame_label,
            open_suggestions=sum(1 for e in self.rejects.entries.values() if not e.confirmed),
        )
        dialog.suppress_result_dialog = not self.show_finalize_results
        self.registry.attach(dialog)
        self._finalize_dialog = dialog
        try:
            accepted = dialog.exec() == FinalizeDialog.DialogCode.Accepted
        finally:
            self._finalize_dialog = None
        if accepted and dialog.result is not None:
            self.store.apply_finalize_result(self.session.folder_path, dialog.result, dialog.plan)
            self.last_finalize_result = dialog.result
            self._rescan()
        finished = accepted and dialog.finished_without_removal
        self.update_counts()
        self.model.refresh_all()
        if self.proxy.active:
            self.proxy.refilter()
        self.focus_main_view()
        if dialog.review_requested:
            self.jump_to_suggestions()
        if finished:  # feature 008: nothing was rejected; no file was touched
            self.notify("Culling finished — nothing removed", 4000)
            if self._offer_export("Export the kept photos now?"):
                self.open_export()

    def _offer_export(self, text: str) -> bool:
        """Yes (Enter) / No (Esc) after finishing; tests answer with ``_export_offer_override``."""
        override = getattr(self, "_export_offer_override", None)
        if override is not None:
            return bool(override(text))
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox(QMessageBox.Icon.Question, "Culling finished", text,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setInformativeText("Nothing was removed. The export moves the kept photos into one folder per "
                               "group, after its own overview.")
        box.setDefaultButton(QMessageBox.StandardButton.Yes)
        box.setEscapeButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    # -- export (feature 003 US4) ------------------------------------------------------------

    def export_dialog(self) -> Any:
        """The export overview for the current folder (not shown yet), or None with a message."""
        if self.session is None or self.history is None:
            return None
        if self.store.read_only:
            self.notify("The catalog is read-only: exporting is not possible in this window", 4000)
            return None
        if self.grouping is None:
            self.notify("Groups are not ready yet", 2500)
            return None
        from laica.core.export import default_target
        from laica.ui.export_dialog import ExportDialog

        last = self.store.get_setting("export.last_target_parent") or ""
        parent = Path(last) if last and Path(last).is_dir() else None
        dialog = ExportDialog(
            self, self.session, lambda: self.grouping, self.bridge,  # type: ignore[arg-type, return-value]
            default_target(self.session.folder_path, parent),
            rename_group=self.rename_group_by_id, show_unmarked=lambda: self.set_mark_filter(Mark.NONE),
            on_exported=self._on_exported, stacks=lambda: list(self.stacks),
        )
        self.registry.attach(dialog)
        self._export_dialog = dialog
        dialog.finished.connect(lambda _code: setattr(self, "_export_dialog", None))
        return dialog

    def open_export(self) -> None:
        dialog = self.export_dialog()
        if dialog is None:
            return
        try:
            dialog.exec()
        finally:
            self._export_dialog = None
        self.focus_main_view()

    def _export_call(self, name: str) -> None:
        dialog = self._export_dialog
        if dialog is not None:
            getattr(dialog, name)()

    def rename_group_by_id(self, group_id: str, name: str) -> None:
        """A rename from the export overview: an ordinary, undoable grouping change."""
        if self.grouping is None or self.store.read_only:
            return
        g = self.grouping.by_id(group_id)
        if g is not None and name != self.grouping.display_name(g):
            from laica.core.grouping import rename

            self.apply_grouping_change(rename(self.grouping, g, name))

    def _on_exported(self, plan: Any, result: Any) -> None:
        """Record the moved photos (export log), forget them in undo, refresh the gallery (G13)."""
        if self.session is None:
            return
        self.store.apply_export_result(self.session.folder_path, result, plan)
        if self.history is not None:
            self.history.drop_items(set(result.moved_keys))
        if not self.store.read_only:
            self.store.set_setting("export.last_target_parent", str(plan.target.parent))
        n = len(result.moved_keys)
        self.notify(f"Exported {n} photo{'s' if n != 1 else ''} to {plan.target}", 5000)
        self._rescan()

    def _finalize_call(self, name: str) -> None:
        dialog = getattr(self, "_finalize_dialog", None)
        if dialog is not None:
            getattr(dialog, name)()

    def focus_main_view(self) -> None:
        if self.stack.currentIndex() == GALLERY_PAGE:
            self.gallery.list.setFocus()
        elif self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.setFocus()
        elif self.stack.currentIndex() == COMPARE_PAGE:
            self.compare.setFocus()

    # -- sorting -------------------------------------------------------------------------

    def set_sort_order(self, order: SortOrder) -> None:
        if self.session is None:
            return
        self.session.sort_order = order
        self._resort(order)
        self._save_view_state()

    def _resort(self, order: SortOrder) -> None:
        current = self.gallery.list.current_key()
        selected = set(self.gallery.list.selected_keys())
        self.model.sort_by(order)
        self._sync_band_titles()
        self.proxy.invalidate()
        self._restore_selection(current, selected)
        self.gallery.list.update_current_group()
        self.update_photo_info()  # the Group section depends on the order (groups need capture time)

    def _restore_selection(self, current: str | None, selected: set[str]) -> None:
        lst = self.gallery.list
        sm = lst.selectionModel()
        sm.clearSelection()
        from PySide6.QtCore import QItemSelectionModel

        for key in selected:
            row = self.proxy.row_of(key)
            if row is not None:
                sm.select(self.proxy.index(row, 0), QItemSelectionModel.SelectionFlag.Select)
        if current is not None:
            row = self.proxy.row_of(current)
            if row is not None:
                idx = self.proxy.index(row, 0)
                sm.setCurrentIndex(idx, QItemSelectionModel.SelectionFlag.NoUpdate)
                lst.scrollTo(idx)

    # -- thumbnails / previews -----------------------------------------------------------

    def _request_thumbnail(self, key: str) -> None:
        self.previews.request(key, THUMB_EDGE, Priority.VISIBLE)

    def _queue_offscreen_thumbnails(self) -> None:
        for it in self.model.items:
            if it.base_key not in self.model.thumbs:
                self.previews.request(it.base_key, THUMB_EDGE, Priority.OFFSCREEN)

    def _on_visible_changed(self) -> None:
        self.previews.set_visible(self.gallery.list.visible_keys(), THUMB_EDGE)

    def _thumb_display(self, img: QImage) -> QImage:
        """Display-size copy of a thumbnail, scaled on the worker thread."""
        box = self.gallery.thumb_size
        return img.scaled(box, box, Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)

    def _load_preview_job(self, key: str, max_edge: int | None) -> tuple[Any, ...]:
        """Runs on a worker thread."""
        gen = self._generation
        session = self.session
        it = self.model.item(key)
        if session is None or it is None:
            return gen, PreviewState.ERROR, None, None
        folder = session.folder_path
        if max_edge == THUMB_EDGE and not it.missing:
            src = it.preview_source
            ck = cache_key(folder / src.name, src.size_bytes, src.mtime_ns)
            cached = self.thumb_memory.get(ck)
            if cached is not None:
                return gen, PreviewState.READY, cached, None, self._thumb_display(cached)
            tr: ThumbnailResult = self.decode_pool.run(
                thumbnail_task, it, folder, self.thumb_cache_dir, ck, self.gallery.thumb_size,
            )
            if tr.thumb is None or tr.display is None:
                return gen, tr.state, None, tr.failure, None
            qimg = packed_to_qimage(tr.thumb)
            self.thumb_memory.put(ck, qimg)
            return gen, PreviewState.READY, qimg, None, packed_to_qimage(tr.display)
        res = load_preview(it, folder, max_edge)
        if isinstance(res, PreviewImage):
            return gen, PreviewState.READY, pil_to_qimage(res.image), res
        return gen, res.state, None, res

    def _on_preview_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        _, item_key, max_edge = key
        if isinstance(result, Exception):
            self.model.set_thumbnail(item_key, None, PreviewState.ERROR)
            return
        gen, state, qimg, info = result[:4]
        if gen != self._generation:
            return
        if max_edge == THUMB_EDGE:
            display = result[4] if len(result) > 4 else None
            if qimg is not None and display is not None:
                self.gallery.delegate.seed(item_key, qimg, display)
            self.model.set_thumbnail(item_key, qimg, state)
        self.on_preview_loaded(item_key, max_edge, state, qimg, info)
        shown = self.shown_item()
        if shown is not None and shown.base_key == item_key and not self.sidebar.isHidden():
            self._update_histogram(item_key)  # a better image of the shown photo arrived

    # -- job results ---------------------------------------------------------------------

    def _on_job_result_thread(self, key: Hashable, result: Any) -> None:
        self.bridge.post(self._dispatch_result, (key, result))

    def _dispatch_result(self, payload: tuple[Hashable, Any]) -> None:
        key, result = payload
        kind = key[0] if isinstance(key, tuple) else key
        handler = self._result_handlers.get(str(kind))
        if handler is not None:
            handler(key, result)

    # -- rescans -------------------------------------------------------------------------

    def _rescan(self) -> None:
        if self.session is None:
            return
        folder = self.session.folder_path
        gen = self._generation
        store = self.store

        def work() -> FolderSession:
            return store.open(folder, scan_folder(folder), prune_missing=False)

        run_in_thread(self.bridge, work, lambda res: self._on_rescanned(gen, res))

    def _on_rescanned(self, gen: int, result: object) -> None:
        if gen != self._generation or self.session is None:
            return
        if isinstance(result, Exception):
            self.watcher.mark_unavailable()
            return
        assert isinstance(result, FolderSession)
        old_items = self.model.items
        diff = diff_scan([i for i in old_items if not i.missing], [i for i in result.items if not i.missing])
        missing_now = {i.base_key for i in result.items if i.missing}
        missing_before = {i.base_key for i in old_items if i.missing}
        if not diff and missing_now == missing_before:
            return
        old_map = {it.base_key: it for it in old_items}
        changed = {it.base_key for it in diff.changed}
        merged: list[Item] = []
        for it in result.items:
            prev = old_map.get(it.base_key)
            if prev is not None and it.base_key not in changed and not it.missing:
                it.preview_state = prev.preview_state
                if it.capture_time is None:
                    it.capture_time = prev.capture_time
            merged.append(it)
        current = self.gallery.list.current_key()
        selected = set(self.gallery.list.selected_keys())
        self.session.items = merged
        self.model.set_items(merged, self.session.sort_order)
        for key in changed | missing_now:
            self.model.invalidate_thumbnail(key)
        self._restore_selection(current, selected)
        self.stack.setCurrentIndex(GALLERY_PAGE if merged else EMPTY_PAGE)
        self._start_metadata_pass([it for it in merged if it.base_key in changed or it.base_key not in old_map])
        self.update_counts()
        self.after_items_changed()

    def after_items_changed(self) -> None:
        """Hook for later stories."""

    def _on_availability_changed(self, available: bool) -> None:
        if available:
            if self._unavailable_banner is not None:
                self._unavailable_banner.close_banner()
                self._unavailable_banner = None
            return
        if self._unavailable_banner is None and self.session is not None:
            self._unavailable_banner = self.show_banner(
                f"The folder {self.session.folder_path} is not available right now. Your decisions are "
                "saved; LAICA reconnects automatically when the folder is back.",
                on_close=lambda: setattr(self, "_unavailable_banner", None),
            )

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
        self.status.set_folder(folder.name, str(folder), len(self.model.items))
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

    # -- people (feature 005) ------------------------------------------------------------------

    def ask_face_consent(self) -> bool:
        """The one-time explanation (FR-018a); the answer is stored. ``False`` if declined."""
        asked = self._consent_override is None
        if not asked:
            allowed = bool(self._consent_override)
        else:
            from laica.ui.face_consent import FaceConsentDialog

            dialog = FaceConsentDialog(self)
            self.registry.attach(dialog)
            allowed = dialog.exec() == FaceConsentDialog.DialogCode.Accepted
        self.people.store.set_setting("faces.consent", "given" if allowed else "declined")
        if not allowed:
            self.people.store.set_setting("faces.enabled", "false")
            if asked:
                self.notify("Face recognition is off (the People menu switches it on)", 4000)
        self._refresh_people()
        return allowed

    def _persons_of(self, key: str) -> set[str]:
        """Who is in the photo — for a closed stack, in any of its frames (FR-007)."""
        st = self.model.stack_of(key)
        if st is not None and st.id not in self.model.open_stacks:
            out: set[str] = set()
            for k in st.members:
                out |= self.people.persons_in(k)
            return out
        return self.people.persons_in(key)

    def _present_of(self, key: str) -> set[str]:
        """Who and what is in the photo — persons and named objects (``obj:<name>``, feature 007);
        for a closed stack, in any of its frames (contracts/subject-rules.md §5)."""
        out = self._persons_of(key)
        st = self.model.stack_of(key)
        if st is not None and st.id not in self.model.open_stacks:
            for k in st.members:
                out |= self.subjects.tokens(k)
        else:
            out |= self.subjects.tokens(key)
        return out

    def filter_label(self, key: str) -> str:
        """A person's name, or an object's name for ``obj:`` filter keys."""
        return key[len(TOKEN):] if key.startswith(TOKEN) else self.people.label(key)

    def _people_badge(self, key: str) -> tuple[int, bool]:
        """(named persons in the photo or its closed stack, all of them only suggested?)"""
        persons = self._persons_of(key)
        named = {k for k in persons if not k.startswith("cluster:")}
        if not named:
            return (0, False)
        st = self.model.stack_of(key)
        members = st.members if st is not None and st.id not in self.model.open_stacks else (key,)
        firm: set[str] = set()
        for k in members:
            firm |= self.people.persons_in(k) - self.people.suggested_only.get(k, set())
        return (len(named), not (named & firm))

    def _units(self, items: set[str]) -> int:
        """Photos counted once per stack (feature 004)."""
        return len({(st.id if (st := self.model.stack_of(k)) is not None else k) for k in items})

    def _refresh_people(self) -> None:
        """People section rows, highlight, filter and badges after any people change."""
        pc = self.people
        if not pc.store.enabled:
            self.sidebar.people.set_rows([], "Face recognition is off (People menu)")
        elif pc.store.consent != "given":
            self.sidebar.people.set_rows([], "Faces are found after you allow it once")
        else:
            rows = self._people_rows()
            note = "Finding faces …" if pc.busy else ("" if rows else "No faces found")
            self.sidebar.people.set_rows(rows, note)
        self._highlight_people()
        if self._board_dialog is not None:
            self._board_dialog.rebuild()
        if self.proxy.person_filter is not None:
            self._apply_filter(self.proxy.refilter)
        self.model.refresh_all()

    def _people_rows(self) -> list[PeopleRow]:
        pc = self.people
        by_key: dict[str, set[str]] = {}
        suggested: dict[str, set[str]] = {}
        for item, keys in pc.item_persons.items():
            for k in keys:
                by_key.setdefault(k, set()).add(item)
        for item, keys in pc.suggested_only.items():
            for k in keys:
                suggested.setdefault(k, set()).add(item)

        def crop(key: str) -> bytes | None:
            faces = sorted(pc.faces_of(key), key=lambda f: -f.score)
            return next((f.crop for f in faces if f.crop), None)

        persons = [PeopleRow(pid, pc.persons[pid].name, self._units(items), crop(pid),
                             self._units(suggested.get(pid, set())), True)
                   for pid, items in by_key.items() if pid in pc.persons]
        persons.sort(key=lambda r: (-r.photos, r.title.casefold()))
        clusters = [PeopleRow(key, pc.label(key), self._units(items), crop(key))
                    for key, items in by_key.items() if key.startswith("cluster:")]
        clusters.sort(key=lambda r: int(r.key.split(":")[1]))
        return persons + clusters

    def _highlight_people(self) -> None:
        it = self.shown_item()
        self.sidebar.people.set_highlight(self.people.persons_in(it.base_key) if it is not None else set())

    def focus_people(self) -> None:
        if not self.sidebar_on:
            self.set_sidebar_visible(True)
        lst = self.sidebar.people.list
        if lst.count() == 0:
            self.notify("No people found in this folder yet", 2500)
            return
        if lst.currentRow() < 0:
            lst.setCurrentRow(0)
        lst.setFocus()
        self.update_key_hints()

    def leave_people(self) -> None:
        self.focus_main_view()
        self.update_key_hints()

    def filter_by_person(self, key: str | None = None, mode: FilterMode | None = None) -> None:
        """Show only photos with the person (Enter); Shift+Enter / Alt+Enter add a person to the
        filter as "together" / "either" (FR-005)."""
        key = key or self.sidebar.people.current_key()
        if key is None:
            return
        current = self.proxy.person_filter
        new = current.with_person(key, mode) if mode is not None and current is not None \
            else PersonFilter(frozenset({key}), mode or FilterMode.ALL)
        self._set_person_filter(new)

    def _set_person_filter(self, flt: PersonFilter | None) -> None:
        self._apply_filter(lambda: self.proxy.set_person_filter(flt))
        if flt is not None:
            self._last_person_filter = flt
            joiner = " and " if flt.mode is FilterMode.ALL else " or "
            names = joiner.join(self.filter_label(k) for k in sorted(flt.ids, key=self.filter_label))
            self.notify(f"Photos with {names} · {self.proxy.rowCount()} shown", 2500)

    def toggle_person_filter(self) -> None:
        if self.proxy.person_filter is not None:
            self._set_person_filter(None)
        elif self._last_person_filter is not None:
            self._set_person_filter(self._last_person_filter)
        else:
            self.notify(f"Choose a person first ({self.registry.action('people.find').shortcut_label()})", 2500)

    def name_person(self) -> None:
        """F2 in the People list: name a cluster (new or existing person) or rename a person."""
        row = self.sidebar.people.current_row()
        if row is None:
            return
        name = self._name_prompt(row.title if row.is_person and not is_auto_name(row.title) else "")
        if not name:
            return
        self._people_message(lambda: self.people.name(row.key, name))

    def _name_prompt(self, current: str) -> str | None:
        """Ask for a name (tests set ``_name_override``)."""
        override = getattr(self, "_name_override", None)
        if override is not None:
            return str(override)
        from PySide6.QtWidgets import QCompleter, QInputDialog, QLineEdit

        dialog = QInputDialog(self)
        dialog.setWindowTitle("Name person")
        dialog.setLabelText("Name (an existing name adds these faces to that person):")
        dialog.setTextValue(current)
        edit = dialog.findChild(QLineEdit)
        if edit is not None:
            edit.setCompleter(QCompleter(sorted(p.name for p in self.people.persons.values())))
        if dialog.exec() != QInputDialog.DialogCode.Accepted:
            return None
        return dialog.textValue().strip() or None

    def _people_message(self, fn: Callable[[], str]) -> None:
        try:
            message = fn()
        except ValueError as exc:
            self.notify(str(exc), 3000)
            return
        undo = self.registry.action("edit.undo").shortcut_label()
        self.notify(f"{message} ({undo} undoes)", 3000)

    def merge_person_next(self) -> None:
        sec = self.sidebar.people
        row = sec.current_row()
        nxt = sec.next_row(row.key) if row is not None else None
        if row is None or nxt is None:
            self.notify("No next person to merge with", 2000)
            return
        self._people_message(lambda: self.people.merge(nxt.key, row.key))

    def merge_people(self, keys: list[str], into: str) -> None:
        """Rows dragged onto another row, or several selected rows: one person (undoable)."""
        self._people_message(lambda: self.people.merge_many(keys, into))

    def merge_selected_people(self) -> None:
        """Shift+M / right-click: the selected rows become one person (the current row's, unless
        only another one has a real name)."""
        sec = self.sidebar.people
        keys = sec.selected_keys()
        into = sec.current_key() if sec.current_key() in keys else (keys[0] if keys else None)
        if into is None or len(keys) < 2:
            self.notify("Select two or more people (Mod / Shift + click) to merge them", 2500)
            return
        self.merge_people([k for k in keys if k != into], into)

    def ignore_person_row(self) -> None:
        row = self.sidebar.people.current_row()
        if row is not None:
            self._people_message(lambda: self.people.ignore(row.key))

    def _face_frames(self, key: str) -> list[tuple[int, tuple[float, float, float, float], str, str]]:
        pc = self.people
        out = []
        for f in pc.faces_in_photo(key):
            if f.state.value == "IGNORED":
                continue
            label = pc.label(f.person_id) if f.person_id else (pc.label(pc.cluster_of[f.id]) if f.id in pc.cluster_of
                                                                else "+")
            out.append((f.id, f.box, label, f.state.value))
        return out

    def _face_menu(self, face_id: int, global_pos: Any) -> None:
        """A face frame was clicked: name, confirm, not this person, ignore (US5)."""
        face = self.people.faces.get(face_id)
        if face is None:
            return
        menu = QMenu(self)
        name = menu.addAction("Name…")
        confirm = menu.addAction("Confirm") if face.state.value == "SUGGESTED" else None
        reject = menu.addAction("Not this person") if face.state.value == "SUGGESTED" else None
        ignore = menu.addAction("Ignore this face")
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        actions = {id(name): "name", id(ignore): "ignore"}
        if confirm is not None and reject is not None:
            actions.update({id(confirm): "confirm", id(reject): "reject"})
        self.face_action(face_id, actions.get(id(chosen), "ignore"))

    def face_action(self, face_id: int, action: str) -> None:
        """One face: name (prompt), confirm, reject, ignore — undoable."""
        from laica.core import faces as fz

        pc = self.people
        face = pc.faces.get(face_id)
        if face is None:
            return
        if action == "confirm":
            pc.confirm([face])
        elif action == "reject":
            pc.reject([face])
        elif action == "ignore":
            pc.apply(fz.ignore_faces([face], True))
        elif action == "name":
            current = pc.label(face.person_id) if face.person_id else ""
            name = self._name_prompt(current)
            if not name:
                return
            existing = next((p for p in pc.persons.values() if p.name.casefold() == name.casefold()), None)
            person = existing or pc.store.new_person(name)
            pc.apply(fz.name_faces([face], person, new=existing is None))
        self.loupe.update()

    def _board_call(self, name: str) -> None:
        dialog = self._board_dialog
        if dialog is not None:
            getattr(dialog, name)()

    def open_people_board(self, scope: str = "folder") -> None:
        """Mod+Shift+M / Mod+Shift+P: the People window, on "This folder" (context S) or on
        "All folders" (the person library, context B); V switches inside."""
        from laica.ui.people_board import FOLDER

        if scope == FOLDER and not self.people.faces:
            scope = "library"
            if not self.people.persons and not self.people.store.persons():
                self.notify("No people found yet", 2500)
                return
        dialog = PeopleBoardDialog(self, self.people, self._name_prompt, self._menu_add, scope=scope)
        self.registry.attach(dialog)
        self._board_dialog = dialog
        self._library_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._board_dialog = None
            self._library_dialog = None
        if dialog.open_folder is not None:
            folder, pid = dialog.open_folder
            self._pending_person_filter = pid
            self.open_folder(Path(folder))
        self._refresh_people()

    def _library_call(self, name: str) -> None:
        dialog = self._library_dialog
        if dialog is not None:
            getattr(dialog, name)()

    def object_choices(self) -> dict[str, str]:
        """Named objects in the folder as find choices: ``obj:dog`` → "dog — 12 photos" (feature 007)."""
        counts: dict[str, int] = {}
        for it in self.model.items:
            if self.model.is_hidden_frame(it.base_key):
                continue
            for token in self._present_of(it.base_key):
                if token.startswith(TOKEN):
                    counts[token] = counts.get(token, 0) + 1
        return {t: f"{t[len(TOKEN):]} — {n} photo{'s' if n != 1 else ''}"
                for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))}

    def find_person(self) -> None:
        """Mod+F: type part of a name or an object (FR-005; feature 007 FR-012)."""
        choices = {k: self.people.label(k) for keys in self.people.item_persons.values() for k in keys}
        choices.update({pid: p.name for pid, p in self.people.persons.items()})
        objects = self.object_choices()
        if not choices and not objects:
            self.notify("No people or objects found in this folder yet", 2500)
            return
        override = getattr(self, "_find_override", None)
        if override is not None:
            from laica.ui.person_find import match_first

            text, mode = override
            key = match_first(text, choices, objects)
        else:
            from laica.ui.person_find import PersonFindDialog

            dialog = PersonFindDialog(self, choices, objects)
            if dialog.exec() != PersonFindDialog.DialogCode.Accepted:
                return
            key, mode = dialog.result_key, dialog.mode
        if key is None:
            self.notify("No person or object with that name", 2000)
            return
        self.filter_by_person(key, mode)

    def _current_key(self) -> str | None:
        return self.loupe.key if self.stack.currentIndex() == LOUPE_PAGE else self.gallery.list.current_key()

    def confirm_people_here(self) -> None:
        """Y: the suggested names in the current photo become confirmed (US3)."""
        key = self._current_key()
        faces = [f for f in self.people.faces_in_photo(key)] if key else []
        n = self.people.confirm(faces)
        self.notify(f"{n} name{'s' if n != 1 else ''} confirmed" if n else "No suggested name in this photo", 2500)

    def confirm_person_all(self, pid: str | None = None) -> None:
        """Shift+Y: all suggestions of a person (the selected People row, else the person suggested
        in the current photo) in one undoable step."""
        if pid is None and self.sidebar.people.has_focus_within():
            pid = self.sidebar.people.current_key()
        if pid is None or pid not in self.people.persons:
            key = self._current_key()
            suggested = [f.person_id for f in self.people.faces_in_photo(key) if f.state.value == "SUGGESTED"] \
                if key else []
            pid = suggested[0] if suggested else None
        if pid is None:
            self.notify("No suggested person here", 2000)
            return
        faces = [f for f in self.people.faces_of(pid) if f.state.value == "SUGGESTED"]
        n = self.people.confirm(faces)
        self.notify(f"{n} suggestion{'s' if n != 1 else ''} of {self.people.label(pid)} confirmed", 2500)

    def reject_people_here(self) -> None:
        """Not this person: the suggested names in the current photo are rejected and remembered."""
        key = self._current_key()
        n = self.people.reject(self.people.faces_in_photo(key)) if key else 0
        self.notify(f"{n} suggestion{'s' if n != 1 else ''} rejected" if n else "No suggested name in this photo",
                    2500)

    def toggle_face_frames(self) -> None:
        """Shift+F in the large view (US5)."""
        self.loupe.show_faces = not self.loupe.show_faces
        self.loupe.update()
        self.notify("Frames shown" if self.loupe.show_faces else "Frames hidden", 1500)

    def toggle_subjects_enabled(self) -> None:
        """Subject and object recognition on / off (feature 007, FR-014)."""
        self.set_subjects_enabled(not self.subjects.enabled)

    def set_subjects_enabled(self, on: bool) -> None:
        if on == self.subjects.enabled:
            return
        self.store.set_setting("subjects.enabled", "true" if on else "false")
        self.subjects.reload_settings()
        self.rejects.recompute()
        self.request_regroup()
        self.update_sidebar_subjects()
        self.loupe.update()
        if on:
            self.subjects.start()
        self.notify("Subject and object recognition " + ("on" if on else "off"), 2000)

    def open_person_library(self) -> None:
        """Mod+Shift+P: the People window on "All folders" (the person library)."""
        self.open_people_board("library")

    def clear_folder_faces(self) -> None:
        """Remove the faces found in this folder (not undoable; persons keep their examples)."""
        if self.session is None or self.people.folder is None:
            return
        if not self._confirm("Clear face data of this folder?",
                             "All faces LAICA found in this folder are removed from this computer. Named "
                             "persons stay in the library. This cannot be undone."):
            return
        folder, store = self.people.folder, self.people.store
        n = self._persist_queue.submit(lambda: store.clear_folder(folder)).result()  # after queued edits
        self.people.drop_folder()
        self.notify(f"Face data of this folder cleared ({n} faces)", 3000)

    def clear_all_people(self) -> None:
        """Settings / library: remove all persons and faces (confirmed, not undoable)."""
        if not self._confirm("Clear all people data?",
                             "All persons, all faces of all folders and all example faces are removed from "
                             "this computer. The photos are not touched. This cannot be undone."):
            return
        store = self.people.store
        counts = self.people.sync(store.clear_all)
        self.people.clear_everything()
        self.notify(f"{counts['persons']} persons and {counts['faces']} faces removed", 4000)

    def toggle_faces_enabled(self) -> None:
        store = self.people.store
        if store.enabled:
            store.set_setting("faces.enabled", "false")
            self.notify("Face recognition off — existing people data is kept until you clear it", 3500)
        else:
            store.set_setting("faces.enabled", "true")
            if store.consent != "given":
                store.set_setting("faces.consent", "unknown")
                self.people._asked = False  # noqa: SLF001
            self.notify("Face recognition on", 2000)
            self.people.start()
        self._refresh_people()

    def _confirm(self, title: str, text: str) -> bool:
        override = getattr(self, "_confirm_override", None)
        if override is not None:
            return bool(override)
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox(QMessageBox.Icon.Warning, title, text,
                          QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Ok, self)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return box.exec() == QMessageBox.StandardButton.Ok

    # -- suggested rejects (feature 006) ---------------------------------------------------------

    def _suggestion_info(self, key: str) -> SuggestionInfo | None:
        e = self.rejects.entries.get(key)
        if e is not None:
            return SuggestionInfo(tuple(h.label for h in e.hits), e.confirmed)
        ref = self.rejects.dup_of.get(key)
        if ref is not None:
            it = self.model.item(ref)
            return SuggestionInfo((), False, it.display_name if it is not None else ref)
        return None

    def _refresh_rejects(self) -> None:
        """After the section or the tabs changed: counts, the large view, the key hints."""
        self.update_counts()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()
        self.update_key_hints()

    # -- background work in the status bar ------------------------------------------------------

    def _update_tasks(self) -> None:
        if self._shut_down:
            return
        running = self.tasks.update()
        self.status.set_tasks(running, self.tasks.stages())

    def _analysis_open(self) -> bool:
        return self.session is not None and not self._shut_down

    def _unanalysed(self, done: Callable[[Item], bool]) -> bool:
        return any(not it.missing and not done(it) for it in self.model.items)

    def _faces_waiting(self) -> bool:
        pc = self.people
        if not self._analysis_open() or not pc.active or pc.folder in pc._cleared:  # noqa: SLF001
            return False
        return self._unanalysed(lambda it: pc.analysed.get(it.base_key) == it.signature
                                or it.base_key in pc._pending)  # noqa: SLF001

    def _quality_waiting(self) -> bool:
        rc = self.rejects
        if not self._analysis_open() or rc.level is Level.OFF:
            return False
        return self._unanalysed(lambda it: it.base_key in rc.measures or it.base_key in rc.unreadable
                                or it.base_key in rc._pending)  # noqa: SLF001

    def _subjects_waiting(self) -> bool:
        sc = self.subjects
        if not self._analysis_open() or not sc.enabled:
            return False
        return self._unanalysed(lambda it: sc.analysed(it.base_key) or it.base_key in sc._pending)  # noqa: SLF001

    def on_subjects_changed(self) -> None:
        """New subjects / objects or subject focus (SubjectsController, debounced): re-derive the
        suggestions, the groups (rule 4b), the sidebar and the frames."""
        if self._shut_down:
            return
        timer = self.rejects._result_timer  # noqa: SLF001 - share the suggestions' debounce
        if not timer.isActive():
            timer.start()
        if not self.subjects.busy:
            self.request_regroup()  # rule 4b: once a day's subjects are complete
        if self.proxy.person_filter is not None:
            self._apply_filter(self.proxy.refilter)  # filters by object follow new results
        self.update_sidebar_subjects()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()

    def update_sidebar_subjects(self) -> None:
        """The sidebar's subjects line (Type section) for the shown photo (FR-011)."""
        it = self.shown_item()
        self.sidebar.set_subjects(self.subjects.describe(it.base_key) if it is not None else None)

    def on_section_changed(self) -> None:
        """The section's members changed (RejectsController.recompute)."""
        if self.proxy.suggested_only:
            self.proxy.refilter()
        lst = self.gallery.list
        if lst.group_flow or lst.group_rows:
            lst.doItemsLayout()
        lst.viewport().update()

    def _on_suggestion_change(self, change: SuggestionChange, undo: bool) -> None:
        """History callback for answers to suggestions (marks and states together)."""
        self.rejects.applied(change, undo)
        self.model.refresh(change.item_keys)
        self.update_counts()
        if self.proxy.active:
            self.update_filter_label()
        if self.gallery.list.group_rows:
            self.gallery.list.viewport().update()
        self.update_photo_info()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()

    def _section_rows(self) -> list[int]:
        return [r for r in range(self.proxy.rowCount())
                if (k := self.proxy.key_at(r)) is not None and k in self.rejects.entries]

    def _go_to_row(self, row: int) -> None:
        if self.stack.currentIndex() == LOUPE_PAGE:
            key = self.proxy.key_at(row)
            if key:
                self._loupe_row = row
                self.show_in_loupe(key)
        else:
            self.gallery.list.select_row(row)

    def _next_in_section(self, base_row: int | None) -> None:
        """After a photo left the section: the photo now in its place, if it is in the section."""
        rows = self._section_rows()
        if not rows:
            if self.stack.currentIndex() == LOUPE_PAGE and base_row is not None:
                self._go_to_row(min(base_row, max(0, self.proxy.rowCount() - 1)))
            return
        target = next((r for r in rows if base_row is not None and r >= base_row), rows[-1])
        self._go_to_row(target)

    def jump_to_suggestions(self) -> None:
        """Shift+R: the first photo of "Suggested to remove"."""
        rows = self._section_rows()
        if not rows:
            self.notify("No suggestions to remove" + (" yet — still analysing" if self.rejects.busy else ""), 2500)
            return
        self._go_to_row(rows[0])
        if self.stack.currentIndex() != LOUPE_PAGE:
            self.gallery.list.scrollTo(self.proxy.index(rows[0], 0),
                                       self.gallery.list.ScrollHint.PositionAtTop)

    def step_suggestion(self, step: int) -> None:
        """B / Shift+B: next / previous open suggestion (wraps)."""
        open_rows = [r for r in self._section_rows()
                     if not self.rejects.entries[self.proxy.key_at(r) or ""].confirmed]
        if not open_rows:
            self.notify("No open suggestions", 2000)
            return
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        row = self.proxy.row_of(current) if current else None
        if row is None:
            target = open_rows[0] if step > 0 else open_rows[-1]
        elif step > 0:
            target = next((r for r in open_rows if r > row), open_rows[0])
        else:
            target = next((r for r in reversed(open_rows) if r < row), open_rows[-1])
        self._go_to_row(target)

    def _apply_suggestion_change(self, change: SuggestionChange | None, message: str) -> bool:
        if change is None or self.history is None:
            return False
        self.history.apply_suggestions(change)
        undo = self.registry.action("edit.undo").shortcut_label()
        self.notify(f"{message} ({undo} undoes)", 3000)
        return True

    def reject_all_suggested(self) -> None:
        """Mod+Shift+B: every open suggestion that is shown (filters respected) → rejected."""
        keys = [k for k in self.proxy.visible_keys() if k in self.rejects.entries]
        change = self.rejects.reject_all_change(keys)
        n = sum(1 for k in keys if not self.rejects.entries[k].confirmed)
        if not self._apply_suggestion_change(change, f"{n} suggested photo{'s' if n != 1 else ''} rejected"):
            self.notify("No open suggestions", 2000)

    def dismiss_suggestions(self) -> None:
        """D: "Not a reject" — the selected suggestions go back where they belong."""
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        if in_loupe:
            tiles = [self.loupe.key] if self.loupe.key else []
        else:
            tiles = self.gallery.list.selected_keys() or (
                [k] if (k := self.gallery.list.current_key()) else [])
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        base_row = self.proxy.row_of(current) if current else None
        was_section = current is not None and self.model.in_section(current)
        change = self.rejects.dismiss_change(tiles)
        n = len([k for k in tiles if k in self.rejects.entries or k in self.rejects.dup_of])
        if not self._apply_suggestion_change(change, f"Not a reject: {n} photo{'s' if n != 1 else ''} back"):
            self.notify("This photo is not suggested", 2000)
            return
        if was_section and current is not None and not self.model.in_section(current):
            self._next_in_section(base_row)

    def toggle_suggestion_details(self) -> None:
        """Shift+D in the large view: where LAICA looked and why."""
        key = self.loupe.key
        if key is None or (key not in self.rejects.entries and key not in self.rejects.dup_of):
            self.notify("This photo is not suggested", 2000)
            return
        self.loupe.show_details = not self.loupe.show_details
        self.loupe.update()

    def _suggestion_details(self, key: str) -> tuple[list[str], list[tuple[tuple[float, float, float, float], str]],
                                                       tuple[float, float, float, float] | None]:
        """(detail texts, checked face boxes, sharpest area) for the large view."""
        e = self.rejects.entries.get(key)
        texts = [f"{h.label}: {h.detail}" for h in e.hits] if e is not None else []
        ref = self.rejects.dup_of.get(key)
        if ref is not None:
            it = self.model.item(ref)
            texts.append(f"Weaker near-duplicate: {it.display_name if it else ref} of the same moment is sharper")
        m = self.rejects.measures.get(key)
        faces = []
        for f in self.rejects.faces_of(key):
            if f.focus is None:
                label = "face"
            elif f.focus != f.focus:  # NaN
                label = "face: cannot judge"
            else:
                label = f"face focus {f.focus:.2f} ({'soft' if f.focus <= 0.3 else 'sharp'})"
            faces.append((f.box, label))
        return texts, faces, (m.sharpest_box() if m is not None else None)

    def _subject_detail(self, key: str) -> str | None:
        """"Show why" outlines the main subject when rule 6b judged it (feature 007, FR-006)."""
        e = self.rejects.entries.get(key)
        if e is None or self.rejects.subject_of(key) is None or any(f.box[2] >= FACE_SEEN for f in self.rejects.faces_of(key)):
            return None
        if not any(h.reason.value in ("SUBJECT_SOFT", "BLURRED") for h in e.hits):
            return None
        info = self.subjects.info(key)
        name = info.subject_name if info is not None else None
        focus = self.subjects.focus_text(key)
        return f"subject{': ' + name if name else ''}" + (f" — focus {focus}" if focus else "")

    def toggle_group_duplicates(self, group_id: str | None = None) -> None:
        """Mod+Shift+D / group right-click: weaker near-duplicates in this group on / off."""
        if group_id is None:
            g = self.current_group()
            group_id = g.id if g is not None else None
        if group_id is None or self.grouping is None or self.grouping.by_id(group_id) is None:
            self.notify("This photo is not in a group", 2000)
            return
        g = self.grouping.by_id(group_id)
        assert g is not None
        on = group_id not in self.rejects.dup_groups
        self.rejects.set_dup_group(group_id, on)
        n = sum(1 for k in g.members if k in self.rejects.dup_of)
        name = self.grouping.display_name(g)
        self.notify(f"Weaker duplicates in “{name}”: {n} marked" if on else
                    f"Weaker duplicates in “{name}” off", 3000)

    def reject_group_duplicates(self, group_id: str | None = None) -> None:
        """Alt+Shift+X: the marked duplicates of this group → rejected (they stay in the group)."""
        if group_id is None:
            g = self.current_group()
            group_id = g.id if g is not None else None
        change = self.rejects.group_reject_change(group_id) if group_id else None
        n = len(change.item_keys) if change is not None else 0
        if not self._apply_suggestion_change(change, f"{n} weaker duplicate{'s' if n != 1 else ''} rejected"):
            self.notify("No marked duplicates in this group", 2000)

    def _loupe_suggestion(self, key: str) -> tuple[tuple[str, ...], bool] | None:
        e = self.rejects.entries.get(key)
        if e is not None:
            return tuple(h.label for h in e.hits), e.confirmed
        if key in self.rejects.dup_of:
            return ("Weaker near-duplicate",), False
        return None

    # -- sharpness mask (feature 006 US6, research R12) ---------------------------------------

    def toggle_sharpness_mask(self) -> None:
        """Shift+S in the large view / comparison: the sharp areas as a coloured overlay."""
        on = not self.loupe.show_mask
        self.store.set_setting("view.sharpness_mask", "true" if on else "false")
        self._set_mask_shown(on)
        self.notify("Sharpness mask on" if on else "Sharpness mask off", 1500)

    def _set_mask_shown(self, on: bool) -> None:
        self.loupe.show_mask = on
        self.compare.show_mask = on
        if on:
            if self.stack.currentIndex() == LOUPE_PAGE and self.loupe.key:
                self._prefetch_viewer()
            for k in self.compare.shown_keys():
                self._request_mask(k, Priority.VIEWER_CURRENT)
        self.loupe.update()
        self.compare.update()

    def _request_mask(self, key: str, prio: Priority) -> None:
        it = self.model.item(key)
        if it is None or it.missing or self.session is None or key in self._mask_pending:
            return
        cached = self._mask_cache.get(key)
        if cached is not None and cached.text("signature") == it.signature:
            return
        from laica.core.quality import QUALITY_EDGE
        from laica.imaging.decode_pool import sharpness_mask_task

        folder, gen = self.session.folder_path, self._generation
        self._mask_pending.add(key)
        self.jobs.submit(("mask", key), prio,
                         lambda it=it: (gen, self.decode_pool.run(sharpness_mask_task, it, folder, QUALITY_EDGE)))

    def _on_mask_result(self, key: Hashable, result: Any) -> None:
        import zlib

        import numpy as np

        assert isinstance(key, tuple)
        item_key = str(key[1])
        self._mask_pending.discard(item_key)
        if isinstance(result, Exception) or result is None:
            return
        gen, data = result
        if gen != self._generation or data is None:
            return
        _k, signature, w, h, blob = data
        alpha = np.frombuffer(zlib.decompress(blob), dtype=np.uint8).reshape(h, w)
        colour = QColor(theme.MASK_CONTRAST if self.store.get_setting("view.sharpness_mask_colour") == "contrast"
                        else theme.MASK_ACCENT)
        bgra = np.empty((h, w, 4), dtype=np.uint8)
        bgra[..., 0], bgra[..., 1], bgra[..., 2] = colour.blue(), colour.green(), colour.red()
        bgra[..., 3] = (alpha.astype(np.uint16) * 115 // 255).astype(np.uint8)  # ~45 % at full sharpness
        img = QImage(bgra.data, w, h, 4 * w, QImage.Format.Format_ARGB32).copy()
        img.setText("signature", signature)
        img.setText("empty", "1" if float(alpha.mean()) < 1.0 else "0")
        self._mask_cache[item_key] = img
        self._mask_cache.move_to_end(item_key)
        while len(self._mask_cache) > 8:  # current ± 2, comparison cells (research R12)
            self._mask_cache.popitem(last=False)
        if self.loupe.key == item_key:
            self.loupe.update()
        if item_key in self.compare.shown_keys():
            self.compare.update()

    def _mask_image(self, key: str) -> QImage | None:
        img = self._mask_cache.get(key)
        it = self.model.item(key)
        if img is not None and it is not None and img.text("signature") == it.signature:
            return img
        if self.loupe.show_mask or self.compare.show_mask:
            self._request_mask(key, Priority.VIEWER_CURRENT)
        return None

    def _mask_note(self, key: str) -> str | None:
        img = self._mask_image(key)
        if img is None:
            return "Sharpness mask …"
        return "No sharp areas found" if img.text("empty") == "1" else None

    def suggestion_settings_changed(self) -> None:
        """Level, reasons or near-duplicates changed in the settings: at once, no new analysis
        (FR-018); switching on from "off" measures the photos not measured yet."""
        self._mask_cache.clear()  # the colour may have changed
        self.rejects.reload_settings()
        self.rejects.recompute()
        self.rejects.start()
        self.loupe.update()
        self.compare.update()

    def toggle_suggested_filter(self) -> None:
        """Alt+B: only the "Suggested to remove" section."""
        on = not self.proxy.suggested_only
        self._apply_filter(lambda: self.proxy.set_suggested_only(on))

    def shutdown(self) -> None:
        """Persist view state and stop background work (idempotent)."""
        if self._shut_down:
            return
        self._shut_down = True
        self._generation += 1  # late worker results are ignored from now on
        self.bridge.closed = True
        self._save_view_timer.stop()
        self._develop_timer.stop()
        self._exposure_timer.stop()
        self._regroup_timer.stop()
        self._desc_defer_timer.stop()
        self._task_timer.stop()
        self.subjects.stop()
        self.rejects._result_timer.stop()  # noqa: SLF001
        self._flush_descriptors()
        self.rejects.flush()
        self.subjects.flush()
        self._persist_queue.shutdown(wait=True)  # a suggestion still being saved finishes first
        self.gallery.flush_pending_save()
        self.flush_metadata(background=False)
        self._save_view_state()
        self.watcher.shutdown()
        self.jobs.shutdown()
        if self._raw_dev is not None:
            self._raw_dev.shutdown()
        self.people.store.close()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self.shutdown()
        super().closeEvent(event)
