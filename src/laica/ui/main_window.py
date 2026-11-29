"""Main window: menus, gallery / large-view stack, banner slot, status bar, folder loading."""

from __future__ import annotations

from collections.abc import Callable, Hashable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QModelIndex, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QDragEnterEvent, QDropEvent, QImage, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from laica.core.metadata import read_metadata
from laica.core.models import FolderSession, Item, ItemMetadata, PreviewState, SortOrder
from laica.core.scanner import FolderUnavailableError, diff_scan, scan_folder
from laica.core.session_store import SessionStore
from laica.imaging.prefetch import JobScheduler, PreviewScheduler, Priority
from laica.imaging.previews import PreviewFailure, PreviewImage, load_preview
from laica.imaging.thumbnail_cache import THUMB_EDGE, ThumbnailCache, cache_key
from laica.platform.paths import app_cache_dir
from laica.ui.folder_watcher import FolderWatcher
from laica.ui.gallery_model import GalleryFilterProxy, GalleryModel, sort_items
from laica.ui.gallery_view import GalleryView
from laica.ui.qt_util import GuiBridge, pil_to_qimage, run_in_thread
from laica.ui.shortcut_overlay import ShortcutOverlay
from laica.ui.shortcuts import ALL_CONTEXTS, ActionRegistry, G, L

EMPTY_PAGE, GALLERY_PAGE, LOUPE_PAGE = 0, 1, 2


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
        self._generation = 0
        self._pending_meta: set[str] = set()
        self.bridge = GuiBridge()
        self.jobs = JobScheduler(self._on_job_result_thread)
        self.previews = PreviewScheduler(self.jobs, self._load_preview_job)
        self.thumb_cache = ThumbnailCache(app_cache_dir())
        self._result_handlers: dict[str, Callable[[Hashable, Any], None]] = {
            "preview": self._on_preview_result,
            "meta": self._on_metadata_result,
        }

        # -- layout ------------------------------------------------------------------------
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.banner_slot = QVBoxLayout()
        self.banner_slot.setContentsMargins(0, 0, 0, 0)
        self.banner_slot.setSpacing(0)
        layout.addLayout(self.banner_slot)
        self.stack = QStackedWidget(central)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.empty_label = QLabel(self.stack)
        self.empty_label.setObjectName("dim")
        self.empty_label.setStyleSheet("font-size: 15px;")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.set_empty_message(
            "Open a folder to start culling\n\n"
            f"{'⌘' if self._is_mac() else 'Ctrl+'}O  ·  or drop a folder here"
        )
        self.stack.addWidget(self.empty_label)

        self.model = GalleryModel()
        self.model.request_thumbnail = self._request_thumbnail
        self.proxy = GalleryFilterProxy()
        self.proxy.setSourceModel(self.model)
        self.gallery = GalleryView(self.proxy, self.store.get_int("thumbnail_size"))
        self.gallery.size_changed.connect(lambda s: self.store.set_setting("thumbnail_size", str(s)))
        self.gallery.list.visible_changed.connect(self._on_visible_changed)
        self.gallery.list.selectionModel().currentChanged.connect(self._on_current_changed)
        self.stack.addWidget(self.gallery)

        # -- status bar ----------------------------------------------------------------------
        self.info_label = QLabel("")
        self.info_label.setObjectName("dim")
        self.counts_label = QLabel("")
        self.filter_label = QLabel("")
        self.statusBar().addWidget(self.info_label, 1)
        self.statusBar().addPermanentWidget(self.filter_label)
        self.statusBar().addPermanentWidget(self.counts_label)
        self.statusBar().addPermanentWidget(self.gallery.size_label)
        self.statusBar().addPermanentWidget(self.gallery.size_slider)

        self.overlay = ShortcutOverlay(registry, central)
        self.watcher = FolderWatcher()
        self.watcher.changed.connect(self._rescan)
        self.watcher.availability_changed.connect(self._on_availability_changed)
        self._unavailable_banner: InfoBanner | None = None

        self._save_view_timer = QTimer(self)
        self._save_view_timer.setSingleShot(True)
        self._save_view_timer.setInterval(500)
        self._save_view_timer.timeout.connect(self._save_view_state)

        self.menus: dict[str, QMenu] = {}
        for name in ("&File", "&Edit", "&View", "&Cull", "&Help"):
            self.menus[name.replace("&", "")] = self.menuBar().addMenu(name)
        self._register_actions()

        if self.store.read_only:
            self.show_banner(
                "The session database was written by a newer LAICA version. It is opened read-only "
                "and your decisions in this window will not be saved."
            )

    # -- actions -------------------------------------------------------------------------

    def _register_actions(self) -> None:
        r = self.registry
        r.register("help.shortcuts", "Show keyboard shortcuts", ["Question", "F1"], ALL_CONTEXTS,
                   self.overlay.toggle, group="Help", global_=True)
        r.register("file.open", "Open folder…", ["Mod+O"], [G, L], self.choose_folder, group="File")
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

        self.add_menu_action("File", "file.open")
        self.add_menu_action("View", "view.smaller")
        self.add_menu_action("View", "view.larger")
        self.menus["View"].addSeparator()
        self.add_menu_action("View", "view.sort_time")
        self.add_menu_action("View", "view.sort_name")
        self.add_menu_action("Help", "help.shortcuts")

    def add_menu_action(self, menu: str, action_id: str) -> QAction:
        action = self.registry.action(action_id)
        label = action.shortcut_label()
        qa = QAction(f"{action.title}\t{label}" if label else action.title, self)
        qa.setToolTip(f"{action.title} ({label})" if label else action.title)
        qa.triggered.connect(lambda _=False, aid=action_id: self.registry.trigger(aid))
        self.menus[menu].addAction(qa)
        return qa

    # -- contexts ------------------------------------------------------------------------

    def active_contexts(self) -> list[str]:
        modal = QApplication.activeModalWidget()
        if modal is not None:
            ctx = getattr(modal, "shortcut_context", None)
            return [ctx] if ctx else []
        if self.overlay.isVisible():
            return []
        if self.stack.currentIndex() == LOUPE_PAGE:
            return [L]
        return [G]

    @staticmethod
    def _is_mac() -> bool:
        import sys

        return sys.platform == "darwin"

    # -- banners -------------------------------------------------------------------------

    def show_banner(self, text: str, on_close: Callable[[], None] | None = None) -> InfoBanner:
        banner = InfoBanner(text, on_close)
        self.banner_slot.addWidget(banner)
        return banner

    def set_empty_message(self, text: str) -> None:
        self.empty_label.setText(text)

    # -- opening a folder ----------------------------------------------------------------

    def choose_folder(self) -> None:
        start = str(self.session.folder_path.parent) if self.session else str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Open folder", start)
        if folder:
            self.open_folder(Path(folder))

    def open_folder(self, folder: Path) -> None:
        self._save_view_state()
        self._generation += 1
        gen = self._generation
        self.jobs.clear()
        self.watcher.stop()
        self._pending_meta.clear()
        self.statusBar().showMessage(f"Opening {folder} …")
        store = self.store

        def work() -> FolderSession:
            return store.open(folder, scan_folder(folder))

        run_in_thread(self.bridge, work, lambda res: self._on_session_loaded(gen, folder, res))

    def _on_session_loaded(self, gen: int, folder: Path, result: object) -> None:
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
        self.setWindowTitle(f"{session.folder_path.name} — LAICA")
        self.model.thumbs.clear()
        self.proxy.clear_filters()
        self.model.set_items(sort_items(session.items, self._initial_order(session)))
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
        self._start_metadata_pass(session.items)
        self._queue_offscreen_thumbnails()
        self.after_session_loaded()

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
        folder = self.session.folder_path
        gen = self._generation
        for it in items:
            if it.missing or self.metadata_complete(it):
                continue
            self._pending_meta.add(it.base_key)
            self.jobs.submit(("meta", it.base_key), Priority.METADATA,
                             lambda it=it: (gen, self.compute_metadata(it, folder)))
        if not self._pending_meta:
            self._on_metadata_pass_done()

    def metadata_complete(self, it: Item) -> bool:
        return it.capture_time is not None

    def compute_metadata(self, it: Item, folder: Path) -> object:
        """Runs on a worker thread. Later stories extend the result (fingerprint)."""
        return read_metadata(it, folder)

    def apply_metadata(self, it: Item, result: object) -> None:
        assert self.session is not None
        meta = result
        assert isinstance(meta, ItemMetadata)
        it.capture_time = meta.capture_time
        it.capture_time_is_fallback = meta.is_fallback
        it.orientation = meta.orientation
        it.full_width, it.full_height = meta.full_width, meta.full_height
        self.store.save_metadata(self.session.folder_path, it.base_key, meta)

    def _on_metadata_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        item_key = key[1]
        if isinstance(result, Exception) or self.session is None:
            self._pending_meta.discard(item_key)
            return
        gen, payload = result
        if gen != self._generation:
            return
        it = self.model.item(item_key)
        if it is not None and not isinstance(payload, Exception):
            self.apply_metadata(it, payload)
            self.model.refresh([item_key])
        self._pending_meta.discard(item_key)
        if not self._pending_meta:
            self._on_metadata_pass_done()

    def _on_metadata_pass_done(self) -> None:
        if self.session is not None and self.session.sort_order is SortOrder.CAPTURE_TIME:
            self._resort(SortOrder.CAPTURE_TIME)
        self.after_metadata_pass()

    def after_metadata_pass(self) -> None:
        """Hook for later stories (moved-folder matching)."""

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
        self.proxy.invalidate()
        self._restore_selection(current, selected)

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

    def _load_preview_job(self, key: str, max_edge: int | None) -> tuple[int, PreviewState, QImage | None, PreviewImage | PreviewFailure | None]:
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
            cached = self.thumb_cache.get(ck)
            if cached is not None:
                return gen, PreviewState.READY, pil_to_qimage(cached), None
            res = load_preview(it, folder, THUMB_EDGE)
            if isinstance(res, PreviewImage):
                self.thumb_cache.put(ck, res.image)
                return gen, PreviewState.READY, pil_to_qimage(res.image), res
            return gen, res.state, None, res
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
        gen, state, qimg, info = result
        if gen != self._generation:
            return
        if max_edge == THUMB_EDGE:
            self.model.set_thumbnail(item_key, qimg, state)
        self.on_preview_loaded(item_key, max_edge, state, qimg, info)

    def on_preview_loaded(self, key: str, max_edge: int | None, state: PreviewState,
                          img: QImage | None, info: object) -> None:
        """Hook for the large view (US3)."""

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
        self.model.set_items(sort_items(merged, self.session.sort_order))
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
        self.update_info()

    def current_item(self) -> Item | None:
        key = self.gallery.list.current_key()
        return self.model.item(key) if key else None

    def update_info(self) -> None:
        it = self.current_item()
        if it is None:
            self.info_label.setText("")
            return
        when = it.capture_time.strftime("%Y-%m-%d %H:%M:%S") if it.capture_time else ""
        if it.capture_time_is_fallback and when:
            when += " (file date)"
        names = " + ".join(f.name for f in it.image_files)
        self.info_label.setText(f"{names}   {when}")

    def update_counts(self) -> None:
        """Kept / rejected / unmarked counts (US2)."""

    def _save_view_state(self) -> None:
        if self.session is None or getattr(self, "_shut_down", False):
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

    def shutdown(self) -> None:
        """Persist view state and stop background work (idempotent)."""
        if getattr(self, "_shut_down", False):
            return
        self._shut_down = True
        self._save_view_timer.stop()
        self._save_view_state()
        self.watcher.stop()
        self.jobs.shutdown()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self.shutdown()
        super().closeEvent(event)
