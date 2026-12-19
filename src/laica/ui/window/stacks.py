"""Stacks (feature 004) — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

from collections.abc import Hashable
from typing import Any

from laica.core import stacks as stack_edits
from laica.core.folders import FolderBoundaryError
from laica.core.imagetypes import stack_name
from laica.core.models import (
    PanoPair,
    SortOrder,
    Stack,
    StackChange,
    StackOrigin,
)
from laica.core.session_store import SessionStore
from laica.core.stacks import Frame, pano_pairs_needed, recognise
from laica.imaging.decode_pool import (
    panorama_pair_task,
)
from laica.imaging.prefetch import Priority, tagged
from laica.ui.gallery_model import (
    sort_items,
)
from laica.ui.window.base import WindowBase
from laica.ui.window.common import (
    GALLERY_PAGE,
    LOUPE_PAGE,
    PANO_BATCH,
)


class StacksMixin(WindowBase):
    # -- stacks (feature 004) ------------------------------------------------------------------

    def recognise_stacks(self) -> None:
        """Form the folder's stacks from the camera markings (and, once analysed, the patterns)."""
        if self.session is None or self._shut_down:
            return
        frames = self._stack_frames()
        fkey = SessionStore.key(self.session.folder_path)
        new = recognise(frames, folder=fkey, stored=self.stacks, dismissed=self.dismissed,
                        descriptors=self.descriptors, pano_pairs=self.pano_pairs, by_folder=self.folders_separated)
        if new == self.stacks:
            return
        self._show_stacks(new)
        if not self.store.read_only:
            self._persist_queue.submit(self.store.save_stacks, self.session.folder_path, list(new),
                                       replace_all=True)
        if self.grouping is not None:
            self.request_regroup(immediate=True)

    def _stack_frames(self) -> list[Frame]:
        items = [it for it in sort_items(list(self.model.items), SortOrder.CAPTURE_TIME, self.folders_separated)
                 if not it.missing]
        return [Frame(it.base_key, it.capture_time, it.display_name, it.shot) for it in items]

    def queue_pano_pairs(self) -> None:
        """Measure the shifts the panorama rule needs (research T6), after the descriptors and at
        analysis priority; then recognise again with the patterns."""
        if self.session is None or self._shut_down:
            return
        frames = self._stack_frames()
        skip = self.analysis_excluded()  # feature 017: duplicates are not analysed
        need = [p for p in pano_pairs_needed(frames, self.stacks)
                if p not in self.pano_pairs and p not in self._pano_pending and not (skip & set(p))]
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
                             tagged(gen, self.decode_pool.run, panorama_pair_task, pairs, folder, cache_dir))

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
        try:
            change = stack_edits.create(keys, self.stacks, self.model.keys(), folder=fkey, shots=shots,
                                        by_folder=self.folders_separated)
        except FolderBoundaryError as exc:  # feature 012
            self.notify(str(exc), 3000)
            return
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
