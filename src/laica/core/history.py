"""Undo / redo of culling decisions and grouping edits (FR-015, data-model.md DecisionChange,
feature 003 research G6).

Changes are applied to the in-memory session and written through to the store. Decisions and
grouping edits share one history, so Mod+Z undoes the user's last action whatever it was. The
history is limited to the current session and capped at ``HISTORY_CAP`` entries.

Groups are owned by the UI (``laica.core.grouping.Grouping``); the history writes them to the
store and reports each applied state through ``on_grouping_change``. Stack edits (feature 004)
work the same way through ``on_stack_change``.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping, Sequence

from laica.core.models import (
    HISTORY_CAP,
    DecisionChange,
    DecisionKind,
    EditChange,
    FolderSession,
    Group,
    GroupingChange,
    Mark,
    PeopleChange,
    PhotoEdit,
    RestoreDecision,
    Stack,
    StackChange,
    SuggestionChange,
    SuggestionState,
    validate_mark,
    validate_rating,
)
from laica.core.session_store import SessionStore

Change = DecisionChange | GroupingChange | StackChange | PeopleChange | SuggestionChange | EditChange


def mark_change(session: FolderSession, keys: Sequence[str], mark: Mark) -> DecisionChange:
    mark = validate_mark(mark)
    items = session.item_map()
    return DecisionChange(
        item_keys=tuple(keys),
        kind=DecisionKind.MARK,
        before={k: items[k].mark for k in keys},
        after=mark,
    )


def rating_change(session: FolderSession, keys: Sequence[str], rating: int) -> DecisionChange:
    rating = validate_rating(rating)
    items = session.item_map()
    return DecisionChange(
        item_keys=tuple(keys),
        kind=DecisionKind.RATING,
        before={k: items[k].rating for k in keys},
        after=rating,
    )


def _removed_ids(old: Sequence[Group], new: Sequence[Group]) -> tuple[str, ...]:
    keep = {g.id for g in new}
    return tuple(g.id for g in old if g.id not in keep)


class DecisionHistory:
    def __init__(self, store: SessionStore, session: FolderSession) -> None:
        self.store = store
        self.session = session
        self._undo: deque[Change] = deque(maxlen=HISTORY_CAP)
        self._redo: list[Change] = []
        self.on_change: Callable[[DecisionChange], None] = lambda _c: None
        # (change, groups now in effect, ids of groups removed by this step)
        self.on_grouping_change: Callable[[GroupingChange, tuple[Group, ...], tuple[str, ...]], None] = (
            lambda _c, _g, _r: None
        )
        # Writes grouping edits to the store; the UI may queue them off the GUI thread (in order).
        self.write_groups: Callable[[Sequence[Group], tuple[str, ...]], object] = (
            lambda groups, removed: store.save_groups(session.folder_path, groups, removed)
        )
        # Feature 004: (change, stacks written by this step, ids of stacks removed by it)
        self.on_stack_change: Callable[[StackChange, tuple[Stack, ...], tuple[str, ...]], None] = (
            lambda _c, _s, _r: None
        )
        # Writes stack edits: (stacks, removed ids, member sets to dismiss, member sets to forget).
        self.write_stacks: Callable[
            [Sequence[Stack], tuple[str, ...], Sequence[Sequence[str]], Sequence[Sequence[str]]], object
        ] = self._store_stacks
        # Feature 005: people edits are written to the people database by the UI (``undo`` tells
        # the direction) and reported back through ``on_people_change``.
        self.write_people: Callable[[PeopleChange, bool], object] = lambda _c, _u: None
        self.on_people_change: Callable[[PeopleChange, bool], None] = lambda _c, _u: None
        # Feature 006: answers to removal suggestions (states written here, the UI re-derives).
        self.write_suggestions: Callable[[Mapping[str, SuggestionState | None]], object] = (
            lambda states: store.save_suggestion_states(session.folder_path, states)
        )
        self.on_suggestion_change: Callable[[SuggestionChange, bool], None] = lambda _c, _u: None
        # Feature 017: rotation / crop (memory first, then written; the UI queues the writes).
        self.write_edits: Callable[[Mapping[str, PhotoEdit]], object] = (
            lambda edits: store.save_edits(session.folder_path, edits)
        )
        self.on_edit_change: Callable[[EditChange, bool], None] = lambda _c, _u: None
        # Writes marks / ratings (the memory is updated first); the UI queues them off the GUI
        # thread, so a decision never waits for the disk.
        self.write_decisions: Callable[[Mapping[str, Mark], Mapping[str, int]], object] = (
            lambda marks, ratings: store.write_decisions(session.folder_path, marks, ratings)
        )

    def _store_stacks(self, stacks: Sequence[Stack], removed: tuple[str, ...],
                      dismiss: Sequence[Sequence[str]], undismiss: Sequence[Sequence[str]]) -> None:
        folder = self.session.folder_path
        self.store.save_stacks(folder, stacks, removed)
        if dismiss:
            self.store.dismiss_stacks(folder, dismiss)
        if undismiss:
            self.store.undismiss_stacks(folder, undismiss)

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    # -- applying values -----------------------------------------------------------------

    def _write(self, kind: DecisionKind, values: Mapping[str, object]) -> None:
        """Set per-key values in memory and in the store (one transaction)."""
        items = self.session.item_map()
        marks: dict[str, Mark] = {}
        ratings: dict[str, int] = {}
        for key, value in values.items():
            it = items.get(key)
            if kind is DecisionKind.MARK:
                assert isinstance(value, str)
                marks[key] = validate_mark(value)
            elif kind is DecisionKind.RATING:
                assert isinstance(value, int)
                ratings[key] = validate_rating(value)
            else:
                assert isinstance(value, tuple)
                mark, rating = value
                marks[key] = validate_mark(mark)
                ratings[key] = validate_rating(rating)
            if it is not None:
                if key in marks:
                    it.mark = marks[key]
                if key in ratings:
                    it.rating = ratings[key]
        self.write_decisions(marks, ratings)

    def _write_groups(self, change: GroupingChange, old: Sequence[Group], new: Sequence[Group]) -> None:
        removed = _removed_ids(old, new)
        self.write_groups(new, removed)
        self.on_grouping_change(change, tuple(new), removed)

    def _write_stacks(self, change: StackChange, undo: bool) -> None:
        old, new = (change.after, change.before) if undo else (change.before, change.after)
        keep = {s.id for s in new}
        removed = tuple(s.id for s in old if s.id not in keep)
        dismiss, undismiss = ((), change.dismissed) if undo else (change.dismissed, ())
        self.write_stacks(new, removed, dismiss, undismiss)
        self.on_stack_change(change, tuple(new), removed)

    def _after_values(self, change: DecisionChange) -> Mapping[str, object]:
        if change.kind is DecisionKind.RESTORE:
            assert isinstance(change.after, Mapping)
            return change.after
        return {k: change.after for k in change.item_keys}

    def _set_restore_decision(self, decision: RestoreDecision, source: str | None = None) -> None:
        self.session.restore_decision = decision
        self.store.set_restore_decision(self.session.folder_path, decision, source)

    def _people(self, change: PeopleChange, undo: bool) -> None:
        self.write_people(change, undo)
        self.on_people_change(change, undo)

    def _suggestions(self, change: SuggestionChange, undo: bool) -> None:
        if undo:
            if change.mark_after is not None:
                self._write(DecisionKind.MARK, dict(change.marks_before))
            self.write_suggestions(change.states_before)
        else:
            if change.mark_after is not None:
                self._write(DecisionKind.MARK, {k: change.mark_after for k in change.item_keys})
            self.write_suggestions(change.states_after)
        self.on_suggestion_change(change, undo)

    def _edits(self, change: EditChange, undo: bool) -> None:
        items = self.session.item_map()
        values = {k: (before if undo else after) for k, (before, after) in change.edits.items()}
        for key, edit in values.items():
            it = items.get(key)
            if it is not None:
                it.edit = edit
        self.write_edits(values)
        self.on_edit_change(change, undo)

    def _do(self, change: Change) -> None:
        if isinstance(change, EditChange):
            self._edits(change, undo=False)
            return
        if isinstance(change, SuggestionChange):
            self._suggestions(change, undo=False)
            return
        if isinstance(change, PeopleChange):
            self._people(change, undo=False)
            return
        if isinstance(change, GroupingChange):
            self._write_groups(change, change.before, change.after)
            return
        if isinstance(change, StackChange):
            self._write_stacks(change, undo=False)
            return
        self._write(change.kind, self._after_values(change))
        if change.kind is DecisionKind.RESTORE:
            self._set_restore_decision(RestoreDecision.RESTORED, self.session.restored_from)

    def _undo_one(self, change: Change) -> None:
        if isinstance(change, EditChange):
            self._edits(change, undo=True)
            return
        if isinstance(change, SuggestionChange):
            self._suggestions(change, undo=True)
            return
        if isinstance(change, PeopleChange):
            self._people(change, undo=True)
            return
        if isinstance(change, GroupingChange):
            self._write_groups(change, change.after, change.before)
            return
        if isinstance(change, StackChange):
            self._write_stacks(change, undo=True)
            return
        self._write(change.kind, change.before)
        if change.kind is DecisionKind.RESTORE:
            self._set_restore_decision(RestoreDecision.NONE)

    def _notify(self, change: Change) -> None:
        if isinstance(change, DecisionChange):
            self.on_change(change)

    # -- public API ----------------------------------------------------------------------

    def apply(self, change: DecisionChange) -> None:
        self._write(change.kind, self._after_values(change))
        self._push(change)

    def apply_grouping(self, change: GroupingChange) -> None:
        """Write a grouping edit to the store, report it and make it undoable."""
        self._write_groups(change, change.before, change.after)
        self._push(change)

    def apply_people(self, change: PeopleChange) -> None:
        """Apply a people edit (feature 005), report it and make it undoable."""
        self._people(change, undo=False)
        self._push(change)

    def drop_people(self, face_ids: set[int], person_ids: set[str]) -> None:
        """Forget people edits that touch deleted faces or persons (not undoable deletions)."""
        def touches(c: Change) -> bool:
            if not isinstance(c, PeopleChange):
                return False
            ids = {f.id for f in (*c.faces_before, *c.faces_after)}
            pids = {p.id for p in (*c.persons_before, *c.persons_after)} | {
                f.person_id for f in (*c.faces_before, *c.faces_after) if f.person_id}
            return bool(ids & face_ids or pids & person_ids)

        kept = [c for c in self._undo if not touches(c)]
        self._undo.clear()
        self._undo.extend(kept)
        self._redo = [c for c in self._redo if not touches(c)]

    def apply_suggestions(self, change: SuggestionChange) -> None:
        """Answer removal suggestions (feature 006): marks and states in one undoable step."""
        self._suggestions(change, undo=False)
        self._push(change)

    def apply_edits(self, change: EditChange) -> None:
        """Rotate / crop photos (feature 017): in memory, written, reported, undoable."""
        self._edits(change, undo=False)
        self._push(change)

    def apply_stacks(self, change: StackChange) -> None:
        """Write a stack edit to the store, report it and make it undoable (feature 004)."""
        self._write_stacks(change, undo=False)
        self._push(change)

    def record(self, change: DecisionChange) -> None:
        """Push a change whose values are already in the store (e.g. a restore); syncs memory."""
        items = self.session.item_map()
        for key, value in self._after_values(change).items():
            it = items.get(key)
            if it is None:
                continue
            if change.kind is DecisionKind.MARK:
                assert isinstance(value, str)
                it.mark = validate_mark(value)
            elif change.kind is DecisionKind.RATING:
                assert isinstance(value, int)
                it.rating = validate_rating(value)
            else:
                assert isinstance(value, tuple)
                it.mark, it.rating = validate_mark(value[0]), validate_rating(value[1])
        if change.kind is DecisionKind.RESTORE:
            self.session.restore_decision = RestoreDecision.RESTORED
        self._push(change)

    def _push(self, change: Change) -> None:
        if len(self._undo) >= HISTORY_CAP:
            self._undo.popleft()
        self._undo.append(change)
        self._redo.clear()
        self._notify(change)

    def undo(self) -> Change | None:
        if not self._undo:
            return None
        change = self._undo.pop()
        self._undo_one(change)
        self._redo.append(change)
        self._notify(change)
        return change

    def redo(self) -> Change | None:
        if not self._redo:
            return None
        change = self._redo.pop()
        self._do(change)
        self._undo.append(change)
        self._notify(change)
        return change

    def drop_items(self, keys: set[str]) -> None:
        """Forget history entries that touch ``keys`` (photos moved out by an export, G13)."""
        def touches(c: Change) -> bool:
            return bool(keys.intersection(c.item_keys))

        kept = [c for c in self._undo if not touches(c)]
        self._undo.clear()
        self._undo.extend(kept)
        self._redo = [c for c in self._redo if not touches(c)]

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
