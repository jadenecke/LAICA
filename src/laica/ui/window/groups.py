"""Photo groups, correcting them, the group gallery, the right-click menu, comparison, export, sorting — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QAction,
)
from PySide6.QtWidgets import (
    QMenu,
    QMessageBox,
)

from laica.core.faces import is_auto_name
from laica.core.folders import FolderBoundaryError
from laica.core.grouping import (
    ContentVec,
    Grouping,
    merge,
    merge_many,
    move,
    regroup_all,
    split,
    suggest,
)
from laica.core.history import mark_change, rating_change
from laica.core.models import (
    DecisionChange,
    Group,
    GroupingChange,
    Item,
    Mark,
    SortOrder,
    StackOrigin,
)
from laica.core.session_store import SessionStore
from laica.core.similarity import Descriptor
from laica.core.subjects import SubjectSign, subject_sign
from laica.imaging.decode_pool import (
    descriptor_batch_task,
)
from laica.imaging.prefetch import PREVIEW_EDGE_SCREEN, Priority, tagged
from laica.imaging.thumbnail_cache import THUMB_EDGE
from laica.ui.compare_view import GRID_SIZES, ComparisonSession, Source
from laica.ui.gallery_model import is_section
from laica.ui.gallery_view import DropTarget
from laica.ui.loupe_view import (
    QUALITY_FULL,
    QUALITY_SCREEN,
    QUALITY_THUMB,
)
from laica.ui.qt_util import run_in_thread
from laica.ui.window.base import WindowBase
from laica.ui.window.common import (
    COMPARE_PAGE,
    DESC_BATCH,
    GALLERY_PAGE,
    LOUPE_PAGE,
    REGROUP_DELAY_MS,
)


class GroupsMixin(WindowBase):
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
            self.duplicates.descriptors_done()  # feature 017: duplicates first, then the analyses
            self.start_analyses()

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
                             tagged(gen, self.decode_pool.run, descriptor_batch_task, batch, folder, cache_dir))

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
            self.duplicates.descriptors_done()  # feature 015: the grids of every photo are known now
            self.start_analyses()  # feature 017: waits until the duplicate check is done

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
        content = self.content_vectors()
        self._grouping_busy = True
        by_folder = self.folders_separated
        run_in_thread(self.bridge, lambda: suggest(items, descs, keep=keep, folder=fkey, stacks=stacks,
                                                   subjects=signs, content=content, by_folder=by_folder),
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

    def content_vectors(self) -> dict[str, ContentVec | None] | None:
        """Feature 011 (rule 4c): the content vector of every described photo (None: unreadable or
        missing). None while describing is switched off."""
        dc = self.descriptions
        if not dc.enabled:
            return None
        out: dict[str, ContentVec | None] = {}
        for it in self.model.items:
            key = it.base_key
            if it.missing or key in dc.unreadable:
                out[key] = None
            else:
                vec = dc.index.vector_of(key)
                if vec is not None:
                    out[key] = vec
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
            grouping.folder_names = self.store.get_bool("groups.folder_names")
            grouping.content_names = self.content_names(grouping)  # feature 010
        self.model.set_grouping(grouping, enabled)
        laid_out = self._sync_band_titles()
        lst = self.gallery.list
        if not laid_out and (lst.group_flow or lst.group_rows) and self.model.keys() == before:
            lst.doItemsLayout()  # same order, other groups: gaps and rows move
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

    def _sync_band_titles(self) -> bool:
        """Band titles on or off as the groups are shown; True when the gallery was laid out."""
        on = self.model.groups_shown and self.model.groups_enabled and not self.gallery.list.group_rows
        return self.gallery.set_band_titles(on)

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

    def folder_safe(self, edit: Callable[[], tuple[Grouping, GroupingChange] | None]
                    ) -> tuple[Grouping, GroupingChange] | None:
        """Run a grouping edit; one that would mix folders (feature 012) is refused with a message."""
        try:
            return edit()
        except FolderBoundaryError as exc:
            self.notify(str(exc), 3000)
            return None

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
        grouping = self.grouping
        if self.apply_grouping_change(self.folder_safe(lambda: merge(grouping, g, other))):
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
        grouping = self.grouping
        if self.apply_grouping_change(self.folder_safe(lambda: move(grouping, keys, target, stacks=self.stacks))):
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
        # Feature 012: a new group at a boundary in another folder would mix folders too.
        beside = self.proxy.key_at(target.row)
        if self.grouping.by_folder and beside is not None and any(
                self.grouping.folder_of(k) != self.grouping.folder_of(beside) for k in keys):
            self.notify("Groups stay within their folder", 3000)
            return
        grouping = self.grouping
        self.apply_grouping_change(self.folder_safe(lambda: move(grouping, keys, group, stacks=self.stacks)))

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
        grouping = self.grouping
        if self.apply_grouping_change(self.folder_safe(lambda: merge_many(grouping, groups))):
            self.notify(f"Merged {len(groups)} groups", 2500)

    def group_from_selection(self) -> None:
        """Shift+J: exactly the selected photos form a new group of their own (undoable)."""
        if not self._can_edit_groups():
            return
        assert self.grouping is not None
        keys = [k for k in self.gallery.list.selected_keys() if self.grouping.find(k) is not None]
        grouping = self.grouping
        if self.apply_grouping_change(self.folder_safe(lambda: move(grouping, keys, None, stacks=self.stacks))):
            n = len(keys)
            self.notify(f"New group of {n} photo{'s' if n != 1 else ''}", 2500)
        else:
            self.notify("The selected photos already form a group", 2500)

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
        add(menu, "cull.finish_group", g is not None and self.session is not None
            and not self.group_finish_scope(g.id).undecided(self.session))  # feature 009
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
        grouping = self.grouping
        if self.apply_grouping_change(self.folder_safe(lambda: merge(grouping, a, b))):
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
        section = self.model.section_heading(group_id) if is_section(group_id) else None
        if section is not None:  # a "Suggested to remove" heading: its reason (feature 006)
            title, members = section
        else:
            g = self.grouping.by_id(group_id) if self.grouping is not None else None
            if g is None:
                return ("Not grouped yet", "")
            title, members = self.grouping.display_name(g), list(g.members)  # type: ignore[union-attr]
        items = [it for k in members if (it := self.model.item(k)) is not None]
        kept = sum(1 for it in items if it.mark is Mark.KEEP)
        rejected = sum(1 for it in items if it.mark is Mark.REJECT)
        unmarked = len(items) - kept - rejected
        n = len(items)
        detail = f"{n} photo{'s' if n != 1 else ''}   ✓ {kept}   ✕ {rejected}   ○ {unmarked}"
        return title, detail

    def _group_header_buttons(self) -> list[tuple[str, str]]:
        def label(aid: str) -> str:
            return self.registry.action(aid).chords[0].label()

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
        section = self.model.section_heading(group_id) if group_id and is_section(group_id) else None
        g = None if section is not None else (self.grouping.by_id(group_id) if group_id else self.current_group())
        if section is not None:  # a "Suggested to remove" heading in the group gallery
            name, members = section
        elif g is not None:
            name, members = self.grouping.display_name(g), list(g.members)
        else:
            self.notify("No group here", 2000)
            return
        items = [it for k in members if (it := self.model.item(k)) is not None]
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
        self.notify(f"Rejected {n} photo{'s' if n != 1 else ''} of “{name}” ({undo} undoes)",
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

    def compare_grid(self, direction: int) -> None:
        """Alt+Plus / Alt+Minus in the comparison: more / fewer photos per page (feature 017)."""
        new = self.compare.step_grid(direction)
        if new is None:
            self.notify("Largest page size" if direction > 0 else "Smallest page size", 1500)

    def _on_compare_grid(self, n: int) -> None:
        self.store.set_setting("compare.grid", str(n))
        self.notify(f"{n} photo{'s' if n != 1 else ''} per page", 1500)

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
        if page == LOUPE_PAGE and self.loupe.crop is not None:
            situation = "crop"  # feature 017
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
        session = ComparisonSession(g.id, source, max(1, min(5, self.store.get_int("compare.min_rating"))), [],
                                    linked=self.store.get_bool("compare.link_zoom"))
        grid = self.store.get_int("compare.grid")  # feature 017
        session.per_page = grid if grid in GRID_SIZES else 4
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

    def _compare_focus(self, dx: int, dy: int) -> None:
        """Arrow keys in the comparison: move the focus to the neighbouring cell."""
        self._compare_do(lambda s: s.move_focus(dx, dy))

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
        following = s.candidates[s.first + s.per_page:s.first + 2 * s.per_page]  # feature 017: the next page
        for key in shown + following:
            zoomed = s.view_of(key).scale is not None  # feature 009: each photo has its own zoom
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

    # -- finish one group (feature 009 US2) --------------------------------------------------

    def _current_group_id(self) -> str | None:
        if self.stack.currentIndex() == COMPARE_PAGE and self.compare.session is not None:
            return self.compare.session.group_id
        key = self.loupe.key if self.stack.currentIndex() == LOUPE_PAGE else self.gallery.list.current_key()
        g = self.grouping.group_of(key) if key and self.grouping is not None else None
        return g.id if g is not None else None

    def group_finish_scope(self, group_id: str) -> Any:
        """The group's photos plus the other frames of its closed stacks (research R4)."""
        from laica.core.finish import FinishScope

        assert self.session is not None and self.grouping is not None
        closed = [st for st in self.stacks if st.id not in self.model.open_stacks]
        return FinishScope.group(self.session, self.grouping, group_id, closed)

    def finish_group(self) -> None:
        """Mod+Shift+Enter: export and trash one group whose photos are all decided."""
        if self.session is None or self.grouping is None:
            self.notify("Groups are not ready yet", 2500)
            return
        gid = self._current_group_id()
        g = self.grouping.by_id(gid) if gid else None
        if g is None:
            return
        scope = self.group_finish_scope(g.id)
        undecided = scope.undecided(self.session)
        if undecided:
            n = len(undecided)
            self.notify(f"{n} photo{'s' if n != 1 else ''} of this group {'is' if n == 1 else 'are'} still "
                        "undecided — decide them first", 4000)
            if self.stack.currentIndex() == COMPARE_PAGE:
                self.close_compare()
            row = self.proxy.row_of(undecided[0])
            if row is not None:
                self._go_to_row(row)
            return
        name = self.grouping.display_name(g)
        following = self._first_key_after_group(g.id)
        dialog = self.open_finish(scope, focus="export", title=f"Finish group “{name}”")
        if dialog is None or dialog.finish_result is None:
            return
        # T018: the group's photos are gone; carry on with the next group.
        if self.stack.currentIndex() == COMPARE_PAGE:
            self.close_compare()
        if following is not None and (row := self.proxy.row_of(following)) is not None:
            self._go_to_row(row)

    def _first_key_after_group(self, group_id: str) -> str | None:
        keys = self.proxy.visible_keys()
        inside = [i for i, k in enumerate(keys) if self._group_id(k) == group_id]
        if not inside:
            return None
        return next((k for k in keys[inside[-1] + 1:] if self._group_id(k) != group_id), None)

    def can_finish_group(self) -> bool:
        if self.session is None or self.grouping is None:
            return False
        gid = self._current_group_id()
        return gid is not None and not self.group_finish_scope(gid).undecided(self.session)

    def toggle_link_zoom(self) -> None:
        """L in the comparison: all photos zoom together, or each on its own (feature 009)."""
        on = not self.store.get_bool("compare.link_zoom")
        if not self.store.read_only:
            self.store.set_setting("compare.link_zoom", "true" if on else "false")
        if self.compare.session is not None:
            self.compare.set_linked(on)
        self.notify("Zoom linked: all photos move together" if on else "Zoom per photo", 2500)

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

    def rename_group_by_id(self, group_id: str, name: str) -> None:
        """A rename from the export overview: an ordinary, undoable grouping change."""
        if self.grouping is None or self.store.read_only:
            return
        g = self.grouping.by_id(group_id)
        if g is not None and name != self.grouping.display_name(g):
            from laica.core.grouping import rename

            self.apply_grouping_change(rename(self.grouping, g, name))

    def focus_main_view(self) -> None:
        if self.stack.currentIndex() == GALLERY_PAGE:
            self.gallery.list.setFocus()
        elif self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.setFocus()
        elif self.stack.currentIndex() == COMPARE_PAGE:
            self.compare.setFocus()

    # -- sorting -------------------------------------------------------------------------

    @property
    def folders_separated(self) -> bool:
        """Feature 015: the open folder's subfolders are separated (feature 012) or one folder."""
        return self.session.folder_sections if self.session is not None else True

    def toggle_folder_sections(self) -> None:
        """Mod+Shift+E: separate the subfolders, or treat the tree as one folder (per folder)."""
        if self.session is None:
            return
        on = not self.session.folder_sections
        self.session.folder_sections = on
        if not self.store.read_only:
            self._persist_queue.submit(self.store.set_folder_sections, self.session.folder_path, on)
        self.model.by_folder = on
        self.gallery.list.folder_sections = on
        if self.grouping is not None:  # the same groups under the new rule; suggested again below
            self.show_grouping(Grouping(self.grouping.groups, self.grouping.items, on))
        self._resort(self.session.sort_order)
        self.gallery.list.doItemsLayout()
        self.recognise_stacks()
        if self.grouping is not None:
            self.request_regroup(immediate=True)
        self.notify("Folders separated" if on else "Folders not separated: the tree counts as one folder", 3000)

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
