"""Finalize: the ONLY module allowed to remove files (constitution Principle III, research R9).

Two phases:

1. ``plan_removal`` builds an immutable ``RemovalPlan`` from the rejected items and the files
   the user unticked in the overview. It is pure: no disk writes.
2. ``execute`` takes that plan plus a ``RemovalConfirmation`` that only the overview dialog creates
   (``RemovalConfirmation.from_user``). It re-checks each file's size and modification time,
   moves files to the trash, and deletes permanently only after a second confirmation.

A ruff ``banned-api`` rule forbids file removal anywhere else in the code base.
"""

from __future__ import annotations

import errno
import os
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from laica.core.models import (
    FailureReason,
    FileRole,
    FolderSession,
    ImageFile,
    Mark,
    RemovalEntry,
    RemovalPlan,
    RemovalResult,
)
from laica.platform.trash import SystemTrash, TrashBackend, TrashUnavailableError

Trash = TrashBackend  # for feature 009's finish module, which may not import the backend itself


class ConfirmationMismatchError(RuntimeError):
    """The confirmation belongs to a different plan (e.g. the plan changed after confirming)."""


_TOKEN = object()


@dataclass(frozen=True)
class RemovalConfirmation:
    """Proof that the user confirmed one specific plan in the overview."""

    plan_id: str
    _token: object = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._token is not _TOKEN:
            raise TypeError("use RemovalConfirmation.from_user(plan)")

    @classmethod
    def from_user(cls, plan: RemovalPlan) -> RemovalConfirmation:
        return cls(plan.id, _TOKEN)


def system_trash() -> TrashBackend:
    return SystemTrash()


# --------------------------------------------------------------------------------------------
# Phase 1: plan
# --------------------------------------------------------------------------------------------


def _split_entry(files: Iterable[ImageFile], unticked: frozenset[str]) -> tuple[list[ImageFile], list[ImageFile]]:
    files = list(files)
    images = [f for f in files if f.is_image]
    ticked_images = {f.name.lower() for f in images if f.name not in unticked}
    all_images_ticked = len(ticked_images) == len(images)
    remove: list[ImageFile] = []
    keep: list[ImageFile] = []
    for f in files:
        if f.is_image:
            ok = f.name not in unticked
        elif f.role is FileRole.SIDECAR and f.sidecar_of is not None:
            ok = f.sidecar_of.lower() in ticked_images and f.name not in unticked
        else:  # shared sidecar
            ok = all_images_ticked and f.name not in unticked
        (remove if ok else keep).append(f)
    return remove, keep


def plan_removal(session: FolderSession, unticked: frozenset[str] = frozenset(),
                 only: frozenset[str] | None = None) -> RemovalPlan:
    """Files to remove: the ticked files of every rejected item (pure, no disk writes).

    ``only`` (feature 009) limits the plan to those items, e.g. one group; ``None`` = all.
    """
    entries: list[RemovalEntry] = []
    scoped = [it for it in session.items if only is None or it.base_key in only]
    for it in scoped:
        if it.mark is not Mark.REJECT:
            continue
        if not any(f.name not in unticked for f in it.image_files):
            continue  # all image files unticked: the item leaves the removal set
        remove, keep = _split_entry(it.files, unticked)
        entries.append(RemovalEntry(it.base_key, it.display_name, tuple(remove), tuple(keep)))
    unmarked = sum(1 for it in scoped if it.mark is Mark.NONE and not it.missing)
    return RemovalPlan(
        id=uuid.uuid4().hex,
        folder_path=session.folder_path,
        entries=tuple(entries),
        unmarked_count=unmarked,
        created_at=datetime.now(UTC),
    )


# --------------------------------------------------------------------------------------------
# Phase 2: execute
# --------------------------------------------------------------------------------------------


def _failure_for(exc: OSError) -> FailureReason:
    if isinstance(exc, FileNotFoundError):
        return FailureReason.MISSING
    if isinstance(exc, PermissionError):
        return FailureReason.PERMISSION_DENIED
    if exc.errno in (errno.EBUSY, errno.ETXTBSY) or getattr(exc, "winerror", None) in (32, 33):
        return FailureReason.LOCKED
    return FailureReason.OTHER


def _unchanged(path: Path, f: ImageFile) -> FailureReason | None:
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return FailureReason.MISSING
    except OSError as exc:
        return _failure_for(exc)
    if st.st_size != f.size_bytes or st.st_mtime_ns != f.mtime_ns:
        return FailureReason.CHANGED_SINCE_PLAN
    return None


def execute(
    plan: RemovalPlan,
    confirmation: RemovalConfirmation,
    trash: TrashBackend,
    on_trash_unavailable: Callable[[list[Path]], bool],
    progress: Callable[[int, int], None] | None = None,
) -> RemovalResult:
    """Remove exactly the files in ``entry.remove`` of each entry; never anything else.

    ``progress(done, total)`` is called after each file moved to the trash (feature 009).
    """
    if not isinstance(confirmation, RemovalConfirmation) or confirmation.plan_id != plan.id:
        raise ConfirmationMismatchError("the confirmation does not belong to this plan")
    result = RemovalResult()
    no_trash: list[tuple[Path, ImageFile]] = []
    files = plan.files_to_remove()
    for done, (_entry, f) in enumerate(files, 1):
        if progress is not None:
            progress(done - 1, len(files))
        path = plan.folder_path / f.name
        problem = _unchanged(path, f)
        if problem is not None:
            result.failed.append((path, problem))
            continue
        try:
            trash.trash(path)
        except TrashUnavailableError:
            no_trash.append((path, f))
            continue
        except OSError as exc:
            result.failed.append((path, _failure_for(exc)))
            continue
        result.trashed.append(path)

    if no_trash:
        if on_trash_unavailable([p for p, _ in no_trash]):
            for path, f in no_trash:
                problem = _unchanged(path, f)  # time has passed while the user decided
                if problem is not None:
                    result.failed.append((path, problem))
                    continue
                try:
                    trash.delete_permanently(path)
                except OSError as exc:
                    result.failed.append((path, _failure_for(exc)))
                    continue
                result.deleted_permanently.append(path)
        else:
            result.failed.extend((p, FailureReason.NO_TRASH_DECLINED) for p, _ in no_trash)
    return result
