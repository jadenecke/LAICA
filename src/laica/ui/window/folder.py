"""Opening a folder, the metadata pass, restore, recent folders, rescans, previews — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Hashable
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import (
    QImage,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from laica.core import anonymous, recent
from laica.core.faces import PersonFilter
from laica.core.folders import Scope, heading_name, is_added, root_key
from laica.core.grouping import Grouping, suggest
from laica.core.history import DecisionHistory
from laica.core.models import (
    Fingerprint,
    FolderSession,
    Item,
    ItemMetadata,
    Mark,
    PreviewState,
    RestoreDecision,
    SessionMatch,
    SortOrder,
)
from laica.core.people_store import PeopleStore
from laica.core.recent import RecentFolder
from laica.core.scanner import FolderUnavailableError, ScanResult, diff_scan, scan_added, scan_tree
from laica.core.session_store import SessionStore
from laica.imaging.decode_pool import (
    ThumbnailResult,
    metadata_batch_task,
    thumbnail_task,
)
from laica.imaging.prefetch import Priority, tagged
from laica.imaging.previews import PreviewImage, load_preview
from laica.imaging.thumbnail_cache import THUMB_EDGE, cache_key
from laica.platform.paths import app_cache_dir
from laica.ui.qt_util import packed_to_qimage, pil_to_qimage, run_in_thread
from laica.ui.restore_banner import RestoreBanner
from laica.ui.window.base import WindowBase
from laica.ui.window.common import (
    EMPTY_PAGE,
    FIRST_PAINT_GRACE_MS,
    GALLERY_PAGE,
    META_BATCH,
    valid_descriptors,
)

log = logging.getLogger(__name__)

LARGE_TREE = 20_000  # feature 012 (FR-014): more photos in a tree than this asks first


def scan_session(store: SessionStore, folder: Path, *, subfolders: bool, limit: int | None = None,
                 ) -> tuple[ScanResult, list[str], list[Path]]:
    """Feature 016: the opened folder plus the folders added to its session (in the worker thread).
    Returns the merged scan, the ``root_key`` of every added folder that was available (the store
    leaves the photos of the others untouched), and all added folders."""
    scan = scan_tree(folder, subfolders=subfolders, limit=limit)
    if scan.over_limit:
        return scan, [], []
    added = store.load_roots(folder)
    available: list[str] = []
    for root in added:
        if not root.is_dir():
            continue  # e.g. a drive not connected: its photos stay as they are
        try:
            extra = scan_added(root, subfolders=subfolders)
        except FolderUnavailableError:
            continue
        scan.items.extend(extra.items)
        scan.directories.extend(extra.directories)
        scan.unreadable.extend(extra.unreadable)
        available.append(root_key(root.resolve().as_posix()))
    return scan, available, added


class LargeTree:
    """The scan of ``folder`` passed ``LARGE_TREE`` photos; the window asks what to open."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder


class FolderMixin(WindowBase):
    # -- opening a folder ----------------------------------------------------------------

    def choose_folder(self) -> None:
        start = str(self.session.folder_path.parent) if self.session else str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Open folder", start)
        if folder:
            self.open_folder(Path(folder))

    def open_folder(self, folder: Path, *, scope: Scope | None = None, large_ok: bool = False,
                    dataset: Path | None = None) -> None:
        """Open ``folder``. Feature 012: with its subfolders unless the preference
        ``folders.subfolders`` is off or ``scope`` says otherwise for this opening; a tree of more
        than ``LARGE_TREE`` photos asks first unless ``large_ok``. Feature 013: with ``dataset``,
        as an anonymous session stored only in that dataset file; without it, a running anonymous
        session ends and the general catalog is used again."""
        self.flush_metadata(background=False)
        self._save_view_state()
        if dataset is not None or self.anonymous:
            self._switch_stores(dataset)
        chosen = scope if scope is not None else (
            Scope.TREE if self.store.get_bool("folders.subfolders") else Scope.TOP)
        self.scope = chosen
        self._generation += 1
        gen = self._generation
        self._analyses_excluded: frozenset[str] | None = None  # feature 017: analyses not started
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
        descriptions = self.descriptions
        dups = self.duplicates

        def work() -> FolderSession | LargeTree:
            pending_saves.result()  # groups saved for the previous folder are in the catalog first
            scan, roots, added = scan_session(store, folder, subfolders=chosen is Scope.TREE,
                                              limit=None if large_ok else LARGE_TREE)
            if scan.over_limit:
                return LargeTree(folder)
            extra["scan"] = scan
            session = store.open(folder, scan.items, scope=chosen, roots=roots)
            session.roots = added
            # Stored groups and descriptors (feature 003, SC-003): shown with the gallery.
            descs = valid_descriptors(session.items, store.load_descriptors(folder))
            stored = store.load_groups(folder)
            extra["descriptors"] = descs
            extra["stored"] = Grouping(stored, session.items, session.folder_sections) if stored else None
            extra["stacks"] = store.load_stacks(folder)
            extra["dismissed"] = store.dismissed_sets(folder)
            extra["pano_pairs"] = store.load_pano_pairs(folder)
            extra["people"] = people.load(SessionStore.key(folder), session.items)
            extra["rejects"] = rejects.load(folder)
            extra["subjects"] = subjects.load(folder)
            extra["descriptions"] = descriptions.load(folder)
            extra["dups"] = dups.load(folder)
            if stored:
                extra["grouping"] = suggest(session.items, descs, keep=extra["stored"],
                                            folder=SessionStore.key(folder), stacks=extra["stacks"],
                                            by_folder=session.folder_sections)
            return session

        run_in_thread(self.bridge, work, lambda res: self._on_session_loaded(gen, folder, res, extra))

    def _on_session_loaded(self, gen: int, folder: Path, result: object,
                           extra: dict[str, Any] | None = None) -> None:
        if gen != self._generation:
            return
        self.statusBar().clearMessage()
        if isinstance(result, LargeTree):  # feature 012 (FR-014): ask before opening a huge tree
            whole = self.ask_large_tree(result.folder)
            if whole is not None:
                self.open_folder(result.folder, scope=Scope.TREE if whole else Scope.TOP, large_ok=True)
            return
        if isinstance(result, FolderUnavailableError):
            self.session = None
            self.model.set_items([])
            self.set_empty_message(f"The folder is not available:\n{folder}\n\n{result}")
            self.stack.setCurrentIndex(EMPTY_PAGE)
            return
        if isinstance(result, Exception):
            log.warning("Could not open %s", folder, exc_info=result)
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
        self.history.on_edit_change = self._on_edit_change  # feature 017
        self.history.write_edits = lambda edits: self._persist_queue.submit(
            self.store.save_edits, folder_path, dict(edits))
        self.history.write_decisions = lambda marks, ratings: self._persist_queue.submit(
            self.store.write_decisions, folder_path, marks, ratings)
        self.history.write_stacks = lambda st, removed, dismiss, undismiss: self._persist_queue.submit(
            history._store_stacks, st, removed, dismiss, undismiss)  # noqa: SLF001
        self.gallery.list.folder_key = SessionStore.key(session.folder_path)
        self.gallery.list.folder_title = self.folder_title  # features 012, 016
        self._close_restore_banner()
        more = len(session.roots)
        plus = f" + {more} folder{'s' if more != 1 else ''}" if more else ""  # feature 016
        self.setWindowTitle(f"{session.folder_path.name}{plus} — LAICA" + (" — Anonymous" if self.anonymous else ""))
        if not self.anonymous:  # feature 013: an anonymous folder is never listed anywhere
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
        self.scan = extra.get("scan")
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
        self.model.by_folder = session.folder_sections  # feature 015
        self.gallery.list.folder_sections = session.folder_sections
        self.model.set_items(session.items, self._initial_order(session))
        self.model.set_stacks(self.stacks)
        self.proxy.person_filter = None
        self._last_person_filter = None
        self.people.folder_loaded(SessionStore.key(session.folder_path), extra.get("people"))
        self.subjects.folder_loaded(SessionStore.key(session.folder_path), session.items, extra.get("subjects"))
        self.rejects.folder_loaded(SessionStore.key(session.folder_path), session.items, extra.get("rejects"))
        self.descriptions.folder_loaded(session.items, extra.get("descriptions"))  # feature 010
        self.duplicates.folder_loaded(session.items, extra.get("dups"))  # feature 015
        self.rejects.copy_of = {}
        self.proxy.set_text_matches(None)
        if self._pending_person_filter is not None:
            self.proxy.person_filter = PersonFilter(frozenset({self._pending_person_filter}))
            self._last_person_filter = self.proxy.person_filter
            self._pending_person_filter = None
        self.proxy.refilter()
        if self.grouping is not None:
            self._persist_grouping(extra.get("stored"), self.grouping)
        self.watcher.watch(session.folder_path, self.scan.directories if self.scan is not None else None)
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
                             tagged(gen, self.compute_metadata, batch, folder))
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
        self.duplicates.update()  # feature 015: candidates from stored descriptors and sizes

    def thumbnail_box_ratio(self) -> float:
        """Height / width of the thumbnail box: the landscape shape if (almost) every photo is
        landscape (no empty band above the photos), else square."""
        aspects = []
        for it in self.model.items:
            if not it.full_width or not it.full_height:
                continue
            w, h = it.full_width, it.full_height  # already upright (metadata applies the orientation)
            aspects.append(h / w)
        if not aspects:
            return 1.0
        landscape = [a for a in aspects if a <= 0.85]
        if len(landscape) < 0.9 * len(aspects):
            return 1.0
        return max(landscape)

    # -- moved-folder restore (FR-017b/c) -------------------------------------------------

    def _maybe_offer_restore(self) -> None:
        session = self.session
        if session is None or self.restore_banner is not None or self.store.read_only or self.anonymous:
            return  # feature 013: nothing from other sessions flows into an anonymous one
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

    # -- recent folders (US5) ------------------------------------------------------------

    def recent_folders(self) -> list[RecentFolder]:
        return recent.parse(self.store.get_setting("recent.folders"))

    def _save_recent(self, entries: list[RecentFolder]) -> None:
        self.store.set_setting("recent.folders", recent.serialise(entries))

    def _remember_recent(self, folder: Path) -> None:
        if not self.store.read_only and not self.anonymous:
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

    # -- added folders (feature 016) --------------------------------------------------------

    def folder_title(self, path: str) -> str:
        """A folder's heading: the opened folder's name, a subfolder path with " › ", or an added
        folder's name (and its subfolders)."""
        session = self.session
        if session is None:
            return heading_name(path)
        if not is_added(path):
            return heading_name(path, session.folder_path.name)
        for root in session.roots:
            base = root.as_posix().rstrip("/")
            if path == base:
                return root.name
            if path.startswith(base + "/"):
                return heading_name(f"{root.name}/{path[len(base) + 1:]}")
        return path

    def add_folder_to_session(self) -> None:
        """Mod+Alt+A: add another folder (with its subfolders) to the open session (feature 016)."""
        session = self.session
        if session is None:
            self.notify("Open a folder first", 2500)
            return
        start = str(session.folder_path.parent)
        if self.anonymous or self._pick_override is not None:
            picked = self.pick_path("Add a folder to this session", folder=True, start=start)
        else:
            chosen = QFileDialog.getExistingDirectory(self, "Add a folder to this session", start)
            picked = Path(chosen) if chosen else None
        if picked is None:
            return
        problem = self.added_folder_problem(picked)
        if problem:
            self.notify(problem, 4000)
            return
        self.store.add_root(session.folder_path, picked)
        self.notify(f"Added “{picked.name}”", 2500)
        self.reload_session()

    def added_folder_problem(self, folder: Path) -> str | None:
        """Why ``folder`` cannot be added to the open session, or None."""
        session = self.session
        assert session is not None
        new = folder.expanduser().resolve()
        if not new.is_dir():
            return "That folder is not available"
        main = session.folder_path.resolve()
        if new == main or main in new.parents:
            return "That folder is already part of this session"
        if new in main.parents:
            return "That folder contains the opened folder: open it instead"
        for root in session.roots:
            r = root.resolve()
            if new == r or r in new.parents:
                return "That folder is already part of this session"
            if new in r.parents:
                return f"That folder contains “{r.name}”, which is already added"
        if self.anonymous and self.dataset_path is not None and not anonymous.location_allowed(self.dataset_path, new):
            return "The anonymous dataset is inside that folder: it cannot be added"
        return None

    def remove_folder_from_session(self) -> None:
        """Mod+Alt+Shift+A: take an added folder out of the session (its photos' decisions stay
        stored and come back when it is added again)."""
        session = self.session
        if session is None or not session.roots:
            self.notify("No folder was added to this session", 2500)
            return
        if self._pick_override is not None:
            picked = self._pick_override("Remove a folder from this session")
        else:
            from PySide6.QtWidgets import QInputDialog

            names = [str(r) for r in session.roots]
            choice, ok = QInputDialog.getItem(self, "Remove a folder from this session",
                                              "Folder (its photos' decisions are kept for later):", names, 0, False)
            picked = Path(choice) if ok and choice else None
        if picked is None:
            return
        self.store.remove_root(session.folder_path, picked)
        self.notify(f"Removed “{picked.name}” from this session", 2500)
        self.reload_session()

    def reload_session(self) -> None:
        """Open the same folder again in the same mode (normal or anonymous)."""
        if self.session is None:
            return
        self.open_folder(self.session.folder_path, dataset=self.dataset_path if self.anonymous else None)

    # -- anonymous sessions (feature 013) ------------------------------------------------

    def _switch_stores(self, dataset: Path | None) -> None:
        """End the current session's writes, then use ``dataset`` (anonymous) or, with ``None``,
        the general catalog and people database again (data-model.md "Session mode")."""
        self._generation += 1  # late results of the old session go nowhere
        self.jobs.clear()
        self._flush_descriptors()
        self.rejects.flush()
        self.subjects.flush()
        self.descriptions.flush()
        self.duplicates.flush()
        self._persist_queue.submit(lambda: None).result()  # every queued write of the old session
        self.session = None
        self.history = None
        self.grouping = None
        self.model.set_items([])
        self.thumb_memory.clear()
        self.model.thumbs.clear()
        if self.anonymous:
            self.store.close()
            self.people.store.close()
        if dataset is None:
            self.store = self.general_store
            self.people.store = self.general_people
            self.thumb_cache_dir = str(app_cache_dir())
            self.anonymous, self.dataset_path = False, None
        else:
            self.store = SessionStore(dataset, anonymous=True, settings_from=self.general_store)
            self.people.store = PeopleStore(dataset, embedded=True)
            # Thumbnails inside the dataset file: a slow photo drive is read once (research A6,
            # revised 2026-12-18 after a 6,000-photo session on a USB drive).
            self.thumb_cache_dir = anonymous.THUMB_PREFIX + str(Path(dataset).resolve())
            self.anonymous, self.dataset_path = True, Path(dataset)
        self.status.set_anonymous(str(self.dataset_path) if self.anonymous else None)
        self.setWindowTitle("LAICA — Anonymous" if self.anonymous else "LAICA")

    def pick_path(self, title: str, *, folder: bool, save: bool = False, start: str = "",
                  default: str = "") -> Path | None:
        """A file or folder chosen in Qt's own dialog (not the platform's, which may remember the
        place outside LAICA; research A7). Tests replace ``_pick_override``."""
        if self._pick_override is not None:
            return self._pick_override(title)
        dlg = QFileDialog(self, title, start)
        dlg.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        dlg.setHistory([])
        if folder:
            dlg.setFileMode(QFileDialog.FileMode.Directory)
            dlg.setOption(QFileDialog.Option.ShowDirsOnly, True)
        elif save:
            dlg.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
            dlg.setNameFilter(f"Anonymous datasets (*{anonymous.SUFFIX});;All files (*)")
            dlg.setDefaultSuffix(anonymous.SUFFIX.lstrip("."))
            dlg.selectFile(default)
        else:
            dlg.setFileMode(QFileDialog.FileMode.ExistingFile)
            dlg.setNameFilter(f"Anonymous datasets (*{anonymous.SUFFIX});;All files (*)")
        chosen = dlg.selectedFiles()[0] if dlg.exec() and dlg.selectedFiles() else None
        dlg.deleteLater()
        return Path(chosen) if chosen else None

    def open_anonymous_folder(self) -> None:
        """Mod+Alt+O: a folder, then where its dataset goes; opens it anonymously (US1)."""
        folder = self.pick_path("Open folder anonymously", folder=True, start=str(Path.home()))
        if folder is None:
            return
        while True:
            path = self.pick_path("Save the anonymous dataset", folder=False, save=True,
                                  start=str(Path.home()), default=anonymous.default_name())
            if path is None:
                return
            if not anonymous.location_allowed(path, folder):
                self.notify("The dataset may not be inside the photo folder: choose another place", 4000)
                continue
            if path.exists():
                try:
                    anonymous.read_identity(path)
                except anonymous.NotADatasetError:
                    self.notify("That file is not an anonymous dataset: choose another name", 4000)
                    continue
                if not self.ask_replace_dataset(path):
                    continue
            break
        try:
            anonymous.create_dataset(path, folder)
        except (OSError, anonymous.NotADatasetError) as exc:
            self.notify(f"Could not create the dataset: {exc}", 5000)
            return
        self.open_folder(folder, dataset=path)

    def open_anonymous_dataset(self, path: Path | None = None) -> None:
        """Mod+Alt+Shift+O: continue an anonymous dataset (US3); a moved folder is located."""
        if path is None:
            path = self.pick_path("Open anonymous dataset", folder=False, start=str(Path.home()))
            if path is None:
                return
        try:
            ident = anonymous.read_identity(path)
        except anonymous.NotADatasetError:
            self.notify("This is not an anonymous LAICA dataset", 4000)
            return
        if ident.newer:
            self.notify("This dataset was made by a newer LAICA", 4000)
            return
        folder = ident.folder
        if not folder.is_dir():
            moved = self.pick_path(f"Where is “{folder.name}” now?", folder=True, start=str(Path.home()))
            if moved is None:
                return
            if not anonymous.location_allowed(path, moved):
                self.notify("The dataset may not be inside the photo folder", 4000)
                return
            anonymous.set_folder(path, moved)
            folder = moved
        self.open_folder(folder, dataset=path)

    def delete_anonymous_dataset(self) -> None:
        """Mod+Alt+Shift+Delete (US4): after confirmation, end the session and overwrite and remove
        its dataset file (contracts/dataset-file.md "Deleting")."""
        if not self.anonymous or self.dataset_path is None:
            self.notify("No anonymous dataset is open", 2500)
            return
        path = self.dataset_path
        if not self.ask_delete_dataset(path):
            return
        self.watcher.stop()
        self._switch_stores(None)  # closes the dataset; back to the general catalog
        try:
            anonymous.delete_dataset(path)
        except (OSError, anonymous.NotADatasetError) as exc:
            self.notify(f"Could not delete the dataset: {exc}", 5000)
            return
        self.set_empty_message("The anonymous dataset was deleted.")
        self.stack.setCurrentIndex(EMPTY_PAGE)
        self.notify("Anonymous dataset deleted", 3000)

    def ask_delete_dataset(self, path: Path) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, "Delete anonymous dataset",
                          f"Delete “{path.name}”?\n\nEverything LAICA kept about this shoot (decisions, groups, "
                          "analysis, faces and names) is overwritten and removed. Your photos are not touched. "
                          "This cannot be undone.\n\nOn SSDs and some file systems old copies of the data "
                          "can remain on the disk until it is reused; an encrypted drive protects them.",
                          parent=self)
        ok = box.addButton("Delete dataset", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is ok

    def ask_replace_dataset(self, path: Path) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, "Replace anonymous dataset",
                          f"“{path.name}” is an anonymous dataset already.\n\nReplace it with a new, empty one? "
                          "Everything in it is deleted; nothing is merged.", parent=self)
        ok = box.addButton("Replace", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is ok

    # -- rescans -------------------------------------------------------------------------

    def _rescan(self) -> None:
        if self.session is None:
            return
        folder = self.session.folder_path
        gen = self._generation
        store = self.store

        scans: list[ScanResult] = []

        scope: Scope = self.scope

        def work() -> FolderSession:
            scan, roots, added = scan_session(store, folder, subfolders=scope is Scope.TREE)
            scans.append(scan)
            session = store.open(folder, scan.items, prune_missing=False, scope=scope, roots=roots)
            session.roots = added
            return session

        def done(res: object) -> None:
            if scans and gen == self._generation and not isinstance(res, Exception):
                self.scan_changed(scans[0])
            self._on_rescanned(gen, res)

        run_in_thread(self.bridge, work, done)

    def ask_large_tree(self, folder: Path) -> bool | None:
        """True: open the whole tree; False: only the folder's own photos; None: cancel."""
        box = QMessageBox(QMessageBox.Icon.Question, "Large folder",
                          f"“{folder.name}” and its subfolders hold more than {LARGE_TREE:,} photos.\n\n"
                          "Open all of them (analysing them takes a long time), or only the photos "
                          "directly in this folder?", parent=self)
        whole = box.addButton("Open all", QMessageBox.ButtonRole.AcceptRole)
        top = box.addButton("Only this folder", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(top)
        box.exec()
        clicked = box.clickedButton()
        return True if clicked is whole else False if clicked is top else None

    def scan_changed(self, scan: ScanResult) -> None:
        """Feature 012: the folders of a new scan (the watcher follows new subfolders)."""
        dirs_changed = self.scan is None or self.scan.directories != scan.directories
        self.scan = scan
        if dirs_changed and self.session is not None:
            self.watcher.watch(self.session.folder_path, scan.directories)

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
