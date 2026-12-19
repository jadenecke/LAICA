"""Finish: export the kept photos and move the rejected ones to the Trash in one step (feature 009).

This module plans and runs both parts under **one** confirmation (research R1). It never touches
a file itself: the export part runs ``laica.core.export.execute`` and the Trash part
``laica.core.finalize.execute``, which keep all their safety rules (constitution III; ruff
``banned-api`` and ``tests/unit/test_removal_isolation.py``).

Order (research R3): the export runs first, then the Trash part. A cancelled export does not
start the Trash part; single failed photos in one part do not stop the other.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from laica.core import export as export_mod
from laica.core import finalize as finalize_mod
from laica.core.export import ExportConfirmation, ExportPlan, ExportResult
from laica.core.finalize import ConfirmationMismatchError, RemovalConfirmation, Trash
from laica.core.grouping import Grouping
from laica.core.models import FolderSession, Mark, RemovalPlan, RemovalResult, Stack

__all__ = [
    "ConfirmationMismatchError", "FinishConfirmation", "FinishPlan", "FinishResult", "FinishScope",
    "UndecidedPhotosError", "execute", "plan_finish",
]


class UndecidedPhotosError(ValueError):
    """A group cannot be finished while some of its photos are neither kept nor rejected."""

    def __init__(self, count: int, first_key: str) -> None:
        super().__init__(f"{count} photo{'s' if count != 1 else ''} of this group still undecided")
        self.count = count
        self.first_key = first_key


@dataclass(frozen=True)
class FinishScope:
    """data-model.md FinishScope: the whole folder or one group."""

    group_id: str | None
    keys: frozenset[str]

    @classmethod
    def whole(cls, session: FolderSession) -> FinishScope:
        return cls(None, frozenset(it.base_key for it in session.items if not it.missing))

    @classmethod
    def group(cls, session: FolderSession, grouping: Grouping, group_id: str,
              closed_stacks: Sequence[Stack] = ()) -> FinishScope:
        """The group's members plus the other frames of its closed stacks (research R4)."""
        g = grouping.by_id(group_id)
        if g is None:
            raise KeyError(group_id)
        present = {it.base_key for it in session.items if not it.missing}
        keys: dict[str, None] = {}
        for k in g.members:
            st = next((s for s in closed_stacks if k in s.members), None)
            keys.update(dict.fromkeys(st.members if st is not None else (k,)))
        return cls(group_id, frozenset(k for k in keys if k in present))

    def undecided(self, session: FolderSession) -> list[str]:
        """Keys in scope that are neither kept nor rejected, in gallery order."""
        return [it.base_key for it in session.items
                if it.base_key in self.keys and not it.missing and it.mark is Mark.NONE]


@dataclass(frozen=True)
class FinishPlan:
    """data-model.md FinishPlan; immutable, confirmed as a whole."""

    id: str
    scope: FinishScope
    export: ExportPlan | None
    removal: RemovalPlan | None
    unmarked_keys: tuple[str, ...]
    prefix: bool

    @property
    def is_empty(self) -> bool:
        return self.export is None and self.removal is None

    @property
    def export_count(self) -> int:
        return self.export.photo_count if self.export is not None else 0

    @property
    def trash_count(self) -> int:
        return self.removal.item_count if self.removal is not None else 0

    @property
    def total_bytes(self) -> int:
        return ((self.export.total_bytes if self.export is not None else 0)
                + (self.removal.total_bytes if self.removal is not None else 0))


_TOKEN = object()


@dataclass(frozen=True)
class FinishConfirmation:
    """Proof that the user confirmed one specific finish plan in the overview."""

    plan_id: str
    _token: object = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._token is not _TOKEN:
            raise TypeError("use FinishConfirmation.from_user(plan)")

    @classmethod
    def from_user(cls, plan: FinishPlan) -> FinishConfirmation:
        return cls(plan.id, _TOKEN)


@dataclass
class FinishResult:
    """data-model.md FinishResult."""

    export: ExportResult | None = None
    removal: RemovalResult | None = None
    cancelled: bool = False


def plan_finish(
    session: FolderSession,
    grouping: Grouping,
    scope: FinishScope,
    target: Path | None,
    *,
    export_on: bool = True,
    trash_on: bool = True,
    prefix: bool = False,
    names: Mapping[str, str] | None = None,
    unticked: frozenset[str] = frozenset(),
    stacks: Sequence[Stack] = (),
    stack_names: Mapping[str, str] | None = None,
    flat: bool = False,
) -> FinishPlan:
    """Plan both parts for ``scope`` (reads the target, writes nothing).

    A part that is switched off or has nothing in it is ``None``. A group scope with undecided
    photos raises ``UndecidedPhotosError``. ``target`` may be ``None`` when the export is off.
    """
    undecided = scope.undecided(session)
    if scope.group_id is not None and undecided:
        raise UndecidedPhotosError(len(undecided), undecided[0])
    export: ExportPlan | None = None
    in_scope = [it for it in session.items if it.base_key in scope.keys and not it.missing]
    if export_on and target is not None and any(it.mark is Mark.KEEP for it in in_scope):
        export = export_mod.plan_export(session, grouping, target, names, stacks=stacks,
                                        stack_names=stack_names, only=scope.keys, prefix=prefix, flat=flat)
        if export.photo_count == 0:
            export = None
    removal: RemovalPlan | None = None
    if trash_on and any(it.mark is Mark.REJECT for it in in_scope):
        removal = finalize_mod.plan_removal(session, unticked, only=scope.keys)
        if removal.item_count == 0:
            removal = None
    return FinishPlan(uuid.uuid4().hex, scope, export, removal, tuple(undecided), prefix)


def execute(
    plan: FinishPlan,
    confirmation: FinishConfirmation,
    trash: Trash,
    *,
    on_trash_unavailable: Callable[[list[Path]], bool],
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    render: export_mod.Renderer | None = None,
) -> FinishResult:
    """Run the export part, then the Trash part (contracts/finish-overview.md, Running)."""
    if not isinstance(confirmation, FinishConfirmation) or confirmation.plan_id != plan.id:
        raise ConfirmationMismatchError("the confirmation does not belong to this finish plan")
    result = FinishResult()
    n_export = plan.export.photo_count if plan.export is not None else 0
    n_trash = plan.removal.file_count if plan.removal is not None else 0
    total = n_export + n_trash

    def report(done: int) -> None:
        if progress is not None:
            progress(done, total)

    if plan.export is not None:
        result.export = export_mod.execute(plan.export, ExportConfirmation.from_user(plan.export),
                                           progress=lambda done, _n: report(done), cancelled=cancelled,
                                           render=render)
        if result.export.cancelled:
            result.cancelled = True
            return result
    if cancelled is not None and cancelled():
        result.cancelled = True
        return result
    if plan.removal is not None:
        result.removal = finalize_mod.execute(plan.removal, RemovalConfirmation.from_user(plan.removal), trash,
                                              on_trash_unavailable, progress=lambda done, _n: report(n_export + done))
    report(total)
    return result
