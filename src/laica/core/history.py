"""Undo / redo of culling decisions (FR-015, data-model.md DecisionChange).

Changes are applied to the in-memory session and written through to the store. History is
limited to the current session and capped at ``HISTORY_CAP`` entries.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping, Sequence

from laica.core.models import (
    HISTORY_CAP,
    DecisionChange,
    DecisionKind,
    FolderSession,
    Mark,
    RestoreDecision,
    validate_mark,
    validate_rating,
)
from laica.core.session_store import SessionStore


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


class DecisionHistory:
    def __init__(self, store: SessionStore, session: FolderSession) -> None:
        self.store = store
        self.session = session
        self._undo: deque[DecisionChange] = deque(maxlen=HISTORY_CAP)
        self._redo: list[DecisionChange] = []
        self.on_change: Callable[[DecisionChange], None] = lambda _c: None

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
        folder = self.session.folder_path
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
        self.store.write_decisions(folder, marks, ratings)

    def _after_values(self, change: DecisionChange) -> Mapping[str, object]:
        if change.kind is DecisionKind.RESTORE:
            assert isinstance(change.after, Mapping)
            return change.after
        return {k: change.after for k in change.item_keys}

    def _set_restore_decision(self, decision: RestoreDecision, source: str | None = None) -> None:
        self.session.restore_decision = decision
        self.store.set_restore_decision(self.session.folder_path, decision, source)

    # -- public API ----------------------------------------------------------------------

    def apply(self, change: DecisionChange) -> None:
        self._write(change.kind, self._after_values(change))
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

    def _push(self, change: DecisionChange) -> None:
        self._undo.append(change)
        self._redo.clear()
        self.on_change(change)

    def undo(self) -> DecisionChange | None:
        if not self._undo:
            return None
        change = self._undo.pop()
        self._write(change.kind, change.before)
        if change.kind is DecisionKind.RESTORE:
            self._set_restore_decision(RestoreDecision.NONE)
        self._redo.append(change)
        self.on_change(change)
        return change

    def redo(self) -> DecisionChange | None:
        if not self._redo:
            return None
        change = self._redo.pop()
        self._write(change.kind, self._after_values(change))
        if change.kind is DecisionKind.RESTORE:
            self._set_restore_decision(RestoreDecision.RESTORED, self.session.restored_from)
        self._undo.append(change)
        self.on_change(change)
        return change

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
