"""Suggested rejects in the window (feature 006): measurements, the section, answers.

The window owns one ``RejectsController``. It loads the folder's cached quality measurements and
the user's answers, measures the photos that have none (decode pool, after the descriptors), and
derives the "Suggested to remove" section and the near-duplicate tabs from the stored numbers
whenever decisions, stacks, faces, groups or the settings change (``recompute``). The section is
only a view (research R8): group membership never changes. Answers are ``SuggestionChange``s in
the shared undo history; writes go through the window's ordered persist queue.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Hashable, Sequence
from typing import TYPE_CHECKING, Any

from laica.core import quality as Q
from laica.core.models import (
    Item,
    Mark,
    StackKind,
    SuggestionChange,
    SuggestionState,
    SuggestionStatus,
)
from laica.core.rejects import (
    LABELS,
    DupMember,
    Entry,
    FaceBox,
    Level,
    Reason,
    ReasonHit,
    Role,
    SubjectBox,
    duplicate_marks,
    entry,
    judge,
    section_order,
    subject_candidate,
    subject_focus_needed,
)
from laica.core.similarity import similarity
from laica.imaging.decode_pool import quality_batch_task
from laica.imaging.prefetch import Priority, tagged

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow

RESULT_DELAY_MS = 500
QUALITY_BATCH = 2


def _boxes_key(boxes: Sequence[Sequence[float]]) -> tuple[tuple[float, ...], ...]:
    return tuple(tuple(round(float(v), 4) for v in b) for b in boxes)  # short jobs: a viewer preview never waits long for a free process
BRACKET_KINDS = {StackKind.EXPOSURE_BRACKET, StackKind.DR_BRACKET, StackKind.FLASH_BRACKET, StackKind.ISO_BRACKET,
                 StackKind.MIXED}
FOCUS_KINDS = {StackKind.FOCUS_BRACKET, StackKind.APERTURE_BRACKET}


def role_of(kind: StackKind | None) -> Role:
    if kind in BRACKET_KINDS:
        return Role.BRACKET
    if kind is StackKind.PANORAMA:
        return Role.PANORAMA
    if kind in FOCUS_KINDS:
        return Role.FOCUS
    return Role.NONE


class RejectsController:
    def __init__(self, window: MainWindow) -> None:
        self.w = window
        self.folder: str | None = None
        self.measures: dict[str, Q.QualityMeasure] = {}
        self.unreadable: set[str] = set()
        self.states: dict[str, SuggestionState] = {}
        self.dup_groups: set[str] = set()
        self.entries: dict[str, Entry] = {}  # section members by tile key
        self.order: list[str] = []  # section keys in section order
        self._heading_counts: Counter[Reason] = Counter()  # photos per heading (first reason)
        self.dup_of: dict[str, str] = {}  # weaker frame → the sharper one (tabs in groups)
        self.copy_of: dict[str, str] = {}  # feature 015: exact duplicate → its original
        self._pending: set[str] = set()
        self._batches: dict[str, list[str]] = {}
        self._buffer: list[tuple[str, str, int, bytes]] = []
        self.on_changed: Callable[[], None] = lambda: None
        # Focus measured on the faces (confirms "Subject out of focus"): key → (signature, boxes, scores)
        self.focus: dict[str, tuple[str, tuple[tuple[float, ...], ...], list[float]]] = {}
        self._focus_pending: set[str] = set()
        self.level = Level.CAUTIOUS
        self.off: set[Reason] = set()
        self.duplicates_everywhere = False
        self.reload_settings()
        # New measurements are shown together, at most every RESULT_DELAY_MS: re-arranging the
        # gallery for every result would keep the GUI thread busy during the analysis (P2).
        from PySide6.QtCore import QTimer

        self._result_timer = QTimer()
        self._result_timer.setSingleShot(True)
        self._result_timer.setInterval(RESULT_DELAY_MS)
        self._result_timer.timeout.connect(self.recompute)

    # -- settings ------------------------------------------------------------------------------

    def reload_settings(self) -> None:
        """Level, switches and "duplicates everywhere" from the preferences (read once here, not
        on every change: the store's lock may be held by a background save)."""
        store = self.w.store
        try:
            self.level = Level(store.get_setting("rejects.level") or "cautious")
        except ValueError:
            self.level = Level.CAUTIOUS
        raw = store.get_setting("rejects.off") or ""
        self.off = {Reason(r) for r in raw.split(",") if r in Reason.__members__}
        self.duplicates_everywhere = store.get_bool("rejects.duplicates")

    # -- loading -------------------------------------------------------------------------------

    def load(self, folder: Any) -> dict[str, Any]:
        """Runs in the folder-open worker thread."""
        store = self.w.store
        return {"qualities": store.load_qualities(folder), "states": store.suggestion_states(folder),
                "dup_groups": store.dup_check_groups(folder), "focus": store.load_face_focus(folder)}

    def folder_loaded(self, folder: str, items: Sequence[Item], data: dict[str, Any] | None) -> None:
        self.folder = folder
        self.reload_settings()
        data = data or {}
        signatures = {it.base_key: it.signature for it in items}
        self.measures = {}
        for key, (sig, version, blob) in data.get("qualities", {}).items():
            if signatures.get(key) == sig and version == Q.QUALITY_VERSION:
                try:
                    self.measures[key] = Q.unpack(blob)
                except ValueError:
                    continue
        self.unreadable = set()
        self.states = dict(data.get("states", {}))
        self.focus = {}
        for key, (sig, boxes, scores) in data.get("focus", {}).items():
            if signatures.get(key) == sig:
                try:
                    self.focus[key] = (sig, _boxes_key(json.loads(boxes)), [float(v) for v in json.loads(scores)])
                except (ValueError, TypeError):
                    continue
        self._focus_pending.clear()
        self.dup_groups = set(data.get("dup_groups", set()))
        self._pending.clear()
        self._batches.clear()
        self._buffer.clear()
        self._result_timer.stop()
        self.recompute()

    # -- measuring -----------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        return bool(self._pending)

    def start(self) -> None:
        """After the descriptors: measure the photos without a current measurement (R1)."""
        w = self.w
        if w.session is None or self.level is Level.OFF or w._shut_down:  # noqa: SLF001
            return
        folder_path, gen = w.session.folder_path, w._generation  # noqa: SLF001
        skip = w.analysis_excluded()  # feature 017: duplicates are not analysed
        todo = [it for it in w.model.items if not it.missing and it.base_key not in self.measures
                and it.base_key not in self.unreadable and it.base_key not in self._pending
                and it.base_key not in skip]
        for start in range(0, len(todo), QUALITY_BATCH):
            batch = todo[start:start + QUALITY_BATCH]
            keys = [it.base_key for it in batch]
            self._pending.update(keys)
            self._batches[keys[0]] = keys
            w.jobs.submit(("quality", keys[0]), Priority.ANALYSIS,
                          tagged(gen, w.analysis_pool.run, quality_batch_task, batch, folder_path))

    def on_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        keys = self._batches.pop(str(key[1]), [str(key[1])])
        if isinstance(result, Exception):
            self._pending.difference_update(keys)
            return
        gen, rows = result
        if gen != self.w._generation:  # noqa: SLF001
            return
        for item_key, sig, blob in rows:
            self._pending.discard(item_key)
            if blob is None:
                self.unreadable.add(item_key)
                continue
            try:
                self.measures[item_key] = Q.unpack(blob)
            except ValueError:
                continue
            self._buffer.append((item_key, sig, Q.QUALITY_VERSION, blob))
        if not self._pending or len(self._buffer) >= 64:
            self.flush()
        if not self._pending:
            self._result_timer.stop()
            self.recompute()
        elif not self._result_timer.isActive():
            self._result_timer.start()

    def flush(self) -> None:
        rows, self._buffer = self._buffer, []
        session = self.w.session
        if not rows or session is None:
            return
        store, folder = self.w.store, session.folder_path
        self.w._persist_queue.submit(store.save_qualities, folder, rows)  # noqa: SLF001

    # -- deriving -------------------------------------------------------------------------------

    def faces_of(self, key: str) -> list[FaceBox]:
        pc = self.w.people
        if not pc.active:
            return []
        boxes = [f.box for f in pc.faces_in_photo(key) if f.state.value != "IGNORED"]
        it = self.w.model.item(key)
        cached = self.focus.get(key)
        scores: list[float] | None = None
        if cached is not None and it is not None and cached[0] == it.signature and cached[1] == _boxes_key(boxes):
            scores = cached[2]
        return [FaceBox(b, None, scores[i] if scores is not None else None) for i, b in enumerate(boxes)]

    def subject_of(self, key: str) -> SubjectBox | None:
        """The photo's clear main subject with its measured focus (feature 007; None: off, not
        analysed or no clear subject)."""
        info = self.w.subjects.info(key)
        if info is None or not info.clear or info.box is None:
            return None
        return SubjectBox(info.box, info.subject_name, self.w.subjects.focus_of(key))

    def _request_focus(self, key: str, faces: Sequence[FaceBox]) -> None:
        """Measure the faces themselves (higher resolution) before "Subject out of focus" is shown."""
        w = self.w
        it = w.model.item(key)
        if it is None or w.session is None or key in self._focus_pending:
            return
        from laica.imaging.decode_pool import face_focus_task

        boxes = [f.box for f in faces]
        folder, gen = w.session.folder_path, w._generation  # noqa: SLF001
        self._focus_pending.add(key)
        w.jobs.submit(("focus", key), Priority.BACKGROUND,  # before queued analysis jobs
                      lambda: (gen, boxes, w.analysis_pool.run(face_focus_task, it, folder, boxes)))

    def on_focus(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        item_key = str(key[1])
        self._focus_pending.discard(item_key)
        if isinstance(result, Exception):
            return
        gen, boxes, data = result
        if gen != self.w._generation or data is None:  # noqa: SLF001
            return
        _k, signature, scores = data
        self.focus[item_key] = (signature, _boxes_key(boxes), list(scores))
        session = self.w.session
        if session is not None:
            row = (item_key, signature, json.dumps([list(b) for b in boxes]), json.dumps(scores))
            self.w._persist_queue.submit(self.w.store.save_face_focus, session.folder_path, [row])  # noqa: SLF001
        if not self._result_timer.isActive():
            self._result_timer.start()

    def _unit(self, key: str) -> tuple[list[str], Role] | None:
        """The frames judged for the tile ``key`` and their role; None for a hidden frame."""
        model = self.w.model
        st = model.stack_of(key)
        if st is None:
            return [key], Role.NONE
        role = role_of(st.kind)
        if st.id in model.open_stacks:
            return [key], role
        if st.cover != key:
            return None
        return list(st.members), role

    def hits_for(self, key: str) -> tuple[Any, ...]:
        """The reasons for one tile (best frame of a closed stack, research R3)."""
        unit = self._unit(key)
        if unit is None:
            return ()
        frames, role = unit
        measured = [(k, self.measures[k]) for k in frames if k in self.measures]
        if not measured:
            return ()
        best_key, best = max(measured, key=lambda km: (km[1].peak, -abs(km[1].mean - 0.45)))
        faces = self.faces_of(best_key)
        if (faces and any(f.focus is None for f in faces) and role is not Role.FOCUS
                and Reason.SUBJECT_SOFT not in self.off and subject_candidate(best, faces, self.level)):
            self._request_focus(best_key, faces)  # shown once the faces themselves are measured
        subject = self.subject_of(best_key)
        if subject is not None and subject.focus is None and subject_focus_needed(
                best, faces, subject, level=self.level, role=role):
            self.w.subjects.request_focus(best_key)  # rule 6b: shown once the subject is measured
        hits = judge(best, role=role, faces=faces, level=self.level, off=self.off, subject=subject)
        if subject is None and not self.w.subjects.analysed(best_key) and self.w.subjects.enabled:
            # The subject is not known yet: focus reasons wait for it (a sharp subject would keep
            # the photo), so a photo never appears as "Blurred" and then disappears again.
            hits = tuple(h for h in hits if h.reason not in (Reason.BLURRED, Reason.SUBJECT_SOFT))
        return hits

    def recompute(self) -> None:
        """Section entries and duplicate tabs from the stored numbers (≤ 50 ms / 1,000 photos)."""
        if self.w._shut_down:  # noqa: SLF001 - a late timer after the window closed
            return
        model = self.w.model
        entries: dict[str, Entry] = {}
        if self.level is not Level.OFF and model.items:
            for it in model.items:
                key = it.base_key
                if model.is_hidden_frame(key):
                    continue
                hits = self.hits_for(key) if key in self.measures or model.stack_of(key) else ()
                original = self.copy_of.get(key)  # feature 015: an exact duplicate of another photo
                if original is not None and Reason.COPY not in self.off:
                    other = model.item(original)
                    name = other.display_name if other is not None else original
                    hits = (ReasonHit(Reason.COPY, 1.0, f"same picture as {name}"), *hits)
                e = entry(key, hits, it.mark, self.states.get(key), it.signature)
                if e is not None:
                    entries[key] = e
        times = {it.base_key: it.capture_time for it in model.items}
        order = [e.key for e in section_order(entries.values(), times)]
        self.entries = entries
        self.dup_of = self._duplicates(entries)
        changed = order != self.order
        self.order = order
        self._heading_counts = Counter(entries[k].first for k in order)  # once, not per photo
        model.set_section(order, {k: self.section_info(k) for k in order}, self.dup_of)
        if changed:
            self.w.on_section_changed()
        self.on_changed()

    def section_info(self, key: str) -> tuple[str, str, int, bool]:
        """(heading id, heading label, photos under it, confirmed)."""
        e = self.entries[key]
        first = e.first
        n = self._heading_counts.get(first, 0)
        return f"rejects:{first.value}", LABELS[first], n, e.confirmed

    def _duplicates(self, entries: dict[str, Entry]) -> dict[str, str]:
        w = self.w
        grouping = w.grouping
        if grouping is None or self.level is Level.OFF or Reason.DUPLICATE in self.off:
            return {}
        everywhere = self.duplicates_everywhere
        model = w.model
        descs = w.descriptors

        def sim(a: str, b: str) -> float | None:
            da, db = descs.get(a), descs.get(b)
            return similarity(da, db) if da is not None and db is not None else None

        out: dict[str, str] = {}
        for g in grouping.groups:
            if len(g.members) < 2 or not (everywhere or g.id in self.dup_groups):
                continue
            members: list[DupMember] = []
            for k in g.members:
                it = model.item(k)
                m = self.measures.get(k)
                if it is None or m is None or k in entries or model.is_hidden_frame(k):
                    continue
                st = self.states.get(k)
                if st is not None and st.state is SuggestionStatus.DISMISSED and "DUPLICATE" in st.reasons \
                        and st.signature == it.signature:
                    continue
                if model.stack_of(k) is not None and role_of(model.stack_of(k).kind) is Role.FOCUS:  # type: ignore[union-attr]
                    continue
                faces = [f for f in self.faces_of(k) if f.box[2] >= 0.04]
                sharp = max((m.area_max(f.box) for f in faces), default=m.peak)
                members.append(DupMember(k, it.capture_time, sharp, it.mark is Mark.KEEP))
            # Switched on for this group: the whole group counts; the setting for all groups
            # stays with bursts (frames seconds apart that look alike).
            whole = g.id in self.dup_groups
            for weak, ref in duplicate_marks(members, sim, self.level, whole_group=whole).items():
                it = model.item(weak)
                if it is not None and it.mark is Mark.NONE:
                    out[weak] = ref
        return out

    # -- answers (SuggestionChange) ------------------------------------------------------------

    def _state(self, key: str, status: SuggestionStatus, reasons: Sequence[str]) -> SuggestionState:
        it = self.w.model.item(key)
        return SuggestionState(status, tuple(reasons), it.signature if it is not None else "")

    def mark_change(self, keys: Sequence[str], mark: Mark, label: str | None = None) -> SuggestionChange | None:
        """A keep / reject / unmark on photos that include section entries or duplicate tabs:
        the mark and the answer in one undoable step (research R9); None if none is involved."""
        model = self.w.model
        involved = [k for k in dict.fromkeys(keys) if k in self.entries or k in self.dup_of]
        if not involved:
            return None
        before: dict[str, SuggestionState | None] = {}
        after: dict[str, SuggestionState | None] = {}
        for k in involved:
            before[k] = self.states.get(k)
            reasons = [r.value for r in self.entries[k].reasons] if k in self.entries else ["DUPLICATE"]
            if mark is Mark.REJECT:
                after[k] = self._state(k, SuggestionStatus.CONFIRMED, reasons) if k in self.entries else before[k]
            else:
                after[k] = self._state(k, SuggestionStatus.DISMISSED, reasons)
        marks = {k: it.mark for k in keys if (it := model.item(k)) is not None}
        text = label or {Mark.REJECT: "Reject", Mark.KEEP: "Keep"}.get(mark, "Unmark")
        return SuggestionChange(tuple(marks), marks, mark, before, after, text)

    def dismiss_change(self, keys: Sequence[str]) -> SuggestionChange | None:
        """"Not a reject": the photos leave the section / lose the tab, unmarked (rejected ones
        are unmarked again), not suggested again for these reasons."""
        tiles = [k for k in keys if k in self.entries or k in self.dup_of]
        if not tiles:
            return None
        frames = self.w.expand_closed_stacks(tiles)
        return self.mark_change(frames, Mark.NONE, "Not a reject")

    def reject_all_change(self, keys: Sequence[str]) -> SuggestionChange | None:
        """"Reject all suggested": the open suggestions among ``keys`` (the visible ones)."""
        tiles = [k for k in keys if k in self.entries and not self.entries[k].confirmed]
        if not tiles:
            return None
        return self.mark_change(self.w.expand_closed_stacks(tiles), Mark.REJECT, "Reject all suggested")

    def group_reject_change(self, group_id: str) -> SuggestionChange | None:
        grouping = self.w.grouping
        g = grouping.by_id(group_id) if grouping is not None else None
        if g is None:
            return None
        tiles = [k for k in g.members if k in self.dup_of]
        if not tiles:
            return None
        return self.mark_change(self.w.expand_closed_stacks(tiles), Mark.REJECT, "Reject marked duplicates")

    def applied(self, change: SuggestionChange, undo: bool) -> None:
        """History callback: memory follows the database."""
        states = change.states_before if undo else change.states_after
        for k, st in states.items():
            if st is None:
                self.states.pop(k, None)
            else:
                self.states[k] = st
        self.recompute()

    def set_dup_group(self, group_id: str, on: bool) -> None:
        session = self.w.session
        if session is None:
            return
        if on:
            self.dup_groups.add(group_id)
        else:
            self.dup_groups.discard(group_id)
        self.w._persist_queue.submit(self.w.store.set_dup_check, session.folder_path, [group_id], on)  # noqa: SLF001
        self.recompute()

    def groups_changed(self, old: Sequence[Any], new: Sequence[Any]) -> None:
        """Group edits (feature 003): the switch follows members — rename keeps it, a merge has it
        if either part had it, both parts of a split keep it (data-model.md)."""
        session = self.w.session
        if session is None:
            return
        had = {k for g in old if g.id in self.dup_groups for k in g.members}
        now = {g.id for g in new if g.id in self.dup_groups or had.intersection(g.members)}
        gained = sorted(now - self.dup_groups)
        self.dup_groups = now | {gid for gid in self.dup_groups if gid not in {g.id for g in old}}
        if gained:
            self.w._persist_queue.submit(self.w.store.set_dup_check, session.folder_path, gained, True)  # noqa: SLF001
