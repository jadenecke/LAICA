"""Export: move the kept photos into one folder per group (feature 003 US4, research G11–G13).

With ``laica.core.finalize`` this is the only module that moves or removes the user's files
(constitution Principle III; ruff ``banned-api`` and ``tests/unit/test_removal_isolation.py``).
It uses the same two phases as finalize:

1. ``plan_export`` decides, per kept photo, the sub-folder and the final file names. It reads the
   target to avoid clashes but writes nothing.
2. ``execute`` moves the files, only with an ``ExportConfirmation`` that the export overview
   creates for this exact plan (``ExportConfirmation.from_user``). Each file is checked against
   the plan first; nothing is ever overwritten; a photo whose files cannot all be moved is moved
   back, so it is never split between source and target; cancelling stops between photos.

The layout and naming rules are in ``specs/003-photo-groups/contracts/export-layout.md``;
feature 004 adds a sub-folder per stack with two or more kept frames
(``specs/004-image-type-recognition/contracts/export-layout.md``).
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from laica.core.finalize import ConfirmationMismatchError
from laica.core.grouping import Grouping
from laica.core.imagetypes import stack_name
from laica.core.models import FileRole, FolderSession, ImageFile, Mark, Stack
from laica.platform import fs_move

SINGLES = "Singles"
NAME_MAX = 120
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.IGNORECASE)

__all__ = [
    "SINGLES", "ConfirmationMismatchError", "ExportConfirmation", "ExportEntry", "ExportFolder", "ExportPlan",
    "ExportResult", "ExportTargetError", "PhotoResult", "PhotoStatus", "check_target", "default_target",
    "execute", "plan_export", "sanitise_folder_name",
]


class ExportTargetError(ValueError):
    """The target folder cannot be used (e.g. it is the source folder or inside it)."""


class PhotoStatus(StrEnum):
    MOVED = "MOVED"
    SKIPPED_CHANGED = "SKIPPED_CHANGED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class ExportEntry:
    """One kept photo: all its files and their names in the target folder."""

    item_key: str
    display_name: str
    files: tuple[ImageFile, ...]  # images first, sidecars last (data-model.md ExportPlan.entries)
    target_names: tuple[str, ...]
    group_name: str
    mark: Mark
    rating: int
    stack_folder: str | None = None  # feature 004: sub-folder of its stack inside the group folder

    @property
    def size_bytes(self) -> int:
        return sum(f.size_bytes for f in self.files)

    @property
    def subpath(self) -> str:
        """Where the photo goes inside its export folder ("" or the stack's sub-folder)."""
        return self.stack_folder or ""


@dataclass(frozen=True)
class ExportFolder:
    """A sub-folder of the target (data-model.md ExportPlan.folders)."""

    name: str  # final: sanitised, unique within the plan
    group_ids: tuple[str, ...]
    entries: tuple[ExportEntry, ...]
    exists: bool  # already in the target: photos are added to it
    renamed: bool  # differs from the group's name (clash or unsafe characters)

    @property
    def size_bytes(self) -> int:
        return sum(e.size_bytes for e in self.entries)

    @property
    def stack_folders(self) -> list[tuple[str, int, int]]:
        """``(sub-folder, photos, bytes)`` of each stack sub-folder, in order (feature 004)."""
        out: dict[str, list[int]] = {}
        for e in self.entries:
            if e.stack_folder:
                row = out.setdefault(e.stack_folder, [0, 0])
                row[0] += 1
                row[1] += e.size_bytes
        return [(name, n, size) for name, (n, size) in out.items()]


@dataclass(frozen=True)
class ExportPlan:
    """data-model.md ExportPlan; immutable, confirmed as a whole."""

    id: str
    source: Path
    target: Path
    folders: tuple[ExportFolder, ...]
    unmarked_count: int
    created_at: datetime

    @property
    def entries(self) -> list[tuple[ExportFolder, ExportEntry]]:
        return [(f, e) for f in self.folders for e in f.entries]

    @property
    def photo_count(self) -> int:
        return sum(len(f.entries) for f in self.folders)

    @property
    def file_count(self) -> int:
        return sum(len(e.files) for f in self.folders for e in f.entries)

    @property
    def total_bytes(self) -> int:
        return sum(f.size_bytes for f in self.folders)


@dataclass
class PhotoResult:
    item_key: str
    status: PhotoStatus
    folder: str
    targets: list[Path] = field(default_factory=list)
    reason: str = ""


@dataclass
class ExportResult:
    """data-model.md ExportResult."""

    photos: list[PhotoResult] = field(default_factory=list)
    cancelled: bool = False

    @property
    def moved_keys(self) -> list[str]:
        return [p.item_key for p in self.photos if p.status is PhotoStatus.MOVED]

    def by_status(self, status: PhotoStatus) -> list[PhotoResult]:
        return [p for p in self.photos if p.status is status]


_TOKEN = object()


@dataclass(frozen=True)
class ExportConfirmation:
    """Proof that the user confirmed one specific export plan in the overview."""

    plan_id: str
    _token: object = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._token is not _TOKEN:
            raise TypeError("use ExportConfirmation.from_user(plan)")

    @classmethod
    def from_user(cls, plan: ExportPlan) -> ExportConfirmation:
        return cls(plan.id, _TOKEN)


# --------------------------------------------------------------------------------------------
# Names (contracts/export-layout.md, Names)
# --------------------------------------------------------------------------------------------


def sanitise_folder_name(name: str) -> str:
    """A folder name that is valid on Windows, macOS and Linux."""
    text = _FORBIDDEN.sub("-", name)
    while True:
        stripped = text.strip(" ").rstrip(".").strip(" ")
        if stripped == text:
            break
        text = stripped
    text = text[:NAME_MAX].rstrip(" .")
    if not text:
        return "Group"
    if _RESERVED.match(text):
        text += "_"
    return text


def _with_suffix(name: str, n: int) -> str:
    """``IMG_0412.CR3`` → ``IMG_0412 (2).CR3`` (before the first dot, so stacks keep matching)."""
    if n <= 1:
        return name
    i = name.find(".")
    return f"{name} ({n})" if i <= 0 else f"{name[:i]} ({n}){name[i:]}"


def default_target(source: Path, parent: Path | None = None) -> Path:
    """``<parent of source>/<source name> — export`` (or below the parent used last)."""
    return (parent or source.parent) / f"{source.name} — export"


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
    except ValueError:
        return False
    return True


def _existing_ancestor(path: Path) -> Path:
    p = path
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


def check_target(source: Path, target: Path, total_bytes: int) -> list[str]:
    """Problems with ``target`` for the overview (contracts/export-layout.md, Safety 2)."""
    problems = []
    if _inside(target, source):
        problems.append("The export folder must not be the source folder or inside it.")
        return problems
    base = _existing_ancestor(target)
    if base.exists() and not base.is_dir():
        problems.append(f"{base} is not a folder.")
        return problems
    if not os.access(base, os.W_OK):
        problems.append(f"LAICA cannot write to {base}.")
    elif not fs_move.same_volume(source, base):
        try:
            free = shutil.disk_usage(base).free
        except OSError:
            free = None
        if free is not None and free < total_bytes:
            problems.append(f"Not enough free space on the target drive ({free / 1e9:.1f} GB free, "
                            f"{total_bytes / 1e9:.1f} GB needed).")
    return problems


# --------------------------------------------------------------------------------------------
# Phase 1: plan
# --------------------------------------------------------------------------------------------


def _ordered_files(files: list[ImageFile]) -> tuple[ImageFile, ...]:
    rank = {FileRole.JPEG: 0, FileRole.RAW: 1, FileRole.SIDECAR: 2}
    return tuple(sorted(files, key=lambda f: (rank[f.role], f.name.lower())))


def _existing_names(folder: Path) -> set[str]:
    try:
        return {p.name.lower() for p in folder.iterdir()}
    except OSError:
        return set()


def _stack_folder_names(stacks: Sequence[Stack], session: FolderSession, kept: set[str],
                        stack_names: Mapping[str, str]) -> dict[str, str]:
    """Item key → its stack's sub-folder: "<Kind> <HH-MM-SS>" of the first frame, for stacks with
    two or more kept frames (feature 004, clarification Q5)."""
    items = {it.base_key: it for it in session.items}
    out: dict[str, str] = {}
    for st in stacks:
        keepers = [k for k in st.members if k in kept]
        if len(keepers) < 2:
            continue
        first = items.get(st.members[0])
        cover = items.get(st.cover)
        kind = stack_names.get(st.id) or stack_name(st.kind, cover.shot if cover is not None else None)
        when = first.capture_time.strftime("%H-%M-%S") if first is not None and first.capture_time else ""
        name = sanitise_folder_name(f"{kind} {when}".strip())
        out.update(dict.fromkeys(keepers, name))
    return out


def plan_export(session: FolderSession, grouping: Grouping, target: Path,
                names: Mapping[str, str] | None = None, *, stacks: Sequence[Stack] = (),
                stack_names: Mapping[str, str] | None = None) -> ExportPlan:
    """Which kept photo goes where (contracts/export-layout.md). Reads the target, writes nothing.

    ``names`` overrides group names by group id (edited in the overview). ``stacks`` (feature 004)
    puts each stack with two or more kept frames into a sub-folder of its group's folder;
    ``stack_names`` overrides the kind part of a stack's sub-folder name by stack id.
    """
    target = Path(target)
    if _inside(target, session.folder_path):
        raise ExportTargetError("the export folder must not be the source folder or inside it")
    names = names or {}
    items = {it.base_key: it for it in session.items if not it.missing}
    kept = {k for k, it in items.items() if it.mark is Mark.KEEP}

    # Group the kept photos: own folder for groups of two or more members, Singles otherwise.
    buckets: list[tuple[str, str | None, list[str], list[str]]] = []  # (name, group id, ids, keys)
    singles: list[str] = []
    single_ids: list[str] = []
    placed: set[str] = set()
    stack_of = {k: st.id for st in stacks for k in st.members}
    sub_of = _stack_folder_names(stacks, session, kept, stack_names or {})
    for g in grouping.groups:
        keys = [k for k in g.members if k in kept]
        placed.update(keys)
        if not keys:
            continue
        # A group that is one stack (or one photo) is a single (feature 004).
        units = {stack_of.get(k, k) for k in g.members}
        if len(units) >= 2:
            buckets.append((names.get(g.id) or grouping.display_name(g), g.id, [g.id], keys))
        else:
            singles.extend(keys)
            single_ids.append(g.id)
    singles.extend(sorted(kept - placed, key=grouping.sort_key))  # not grouped yet

    used = {SINGLES.lower()}
    folders: list[ExportFolder] = []

    def make_folder(name: str, final: str, ids: list[str], keys: list[str], group_name: str) -> None:
        path = target / final
        exists = path.is_dir()
        existing = _existing_names(path) if exists else set()
        # Stack sub-folders: unique within this folder, never clashing with a file there.
        subs: dict[str, str] = {}
        used_subs: set[str] = set()
        for key in keys:
            wanted = sub_of.get(key)
            if wanted is None or wanted in subs:
                continue
            final_sub, n = wanted, 1
            while final_sub.lower() in used_subs or (
                    final_sub.lower() in existing and not (path / final_sub).is_dir()):
                n += 1
                final_sub = f"{wanted} ({n})"
            used_subs.add(final_sub.lower())
            subs[wanted] = final_sub
        taken_by_sub: dict[str, set[str]] = {"": existing}
        entries = []
        for key in keys:
            it = items[key]
            sub = subs.get(sub_of.get(key, ""), "")
            if sub not in taken_by_sub:
                taken_by_sub[sub] = _existing_names(path / sub) if (path / sub).is_dir() else set()
            taken = taken_by_sub[sub]
            files = _ordered_files(it.files)
            n = 1
            while any(_with_suffix(f.name, n).lower() in taken for f in files):
                n += 1
            target_names = tuple(_with_suffix(f.name, n) for f in files)
            taken.update(t.lower() for t in target_names)
            entries.append(ExportEntry(key, it.display_name, files, target_names, group_name, it.mark, it.rating,
                                       sub or None))
        folders.append(ExportFolder(final, tuple(ids), tuple(entries), exists, final != name))

    for name, _gid, ids, keys in buckets:
        clean = sanitise_folder_name(name)
        final, n = clean, 1
        # A name used in this plan, or taken in the target by something that is not a folder.
        while final.lower() in used or ((target / final).exists() and not (target / final).is_dir()):
            n += 1
            final = f"{clean} ({n})"
        used.add(final.lower())
        make_folder(clean, final, ids, keys, name)
    if singles:
        make_folder(SINGLES, SINGLES, single_ids, singles, SINGLES)

    unmarked = sum(1 for it in items.values() if it.mark is Mark.NONE)
    return ExportPlan(uuid.uuid4().hex, session.folder_path, target, tuple(folders), unmarked, datetime.now(UTC))


# --------------------------------------------------------------------------------------------
# Phase 2: execute
# --------------------------------------------------------------------------------------------


def _unchanged(path: Path, f: ImageFile) -> bool:
    try:
        st = os.stat(path)
    except OSError:
        return False
    return st.st_size == f.size_bytes and st.st_mtime_ns == f.mtime_ns


def _move_photo(plan: ExportPlan, folder: ExportFolder, entry: ExportEntry) -> PhotoResult:
    """Move all files of one photo, or none of them (moved files go back on any failure)."""
    dest = plan.target / folder.name / entry.subpath
    sources = [plan.source / f.name for f in entry.files]
    if not all(_unchanged(p, f) for p, f in zip(sources, entry.files, strict=True)):
        return PhotoResult(entry.item_key, PhotoStatus.SKIPPED_CHANGED, folder.name,
                           reason="changed or missing since the overview")
    moved: list[tuple[Path, Path]] = []
    try:
        for src, name in zip(sources, entry.target_names, strict=True):
            dst = dest / name
            if os.path.lexists(dst):
                raise FileExistsError(17, "a file with this name is already in the export folder", str(dst))
            fs_move.move(src, dst)
            moved.append((src, dst))
    except OSError as exc:
        problems = []
        for src, dst in reversed(moved):
            try:
                fs_move.move(dst, src)
            except OSError as back:  # pragma: no cover - reported, never silently lost
                problems.append(f"{dst} could not be moved back: {back}")
        reason = str(exc.strerror or exc)
        if problems:
            reason += "; " + "; ".join(problems)
        return PhotoResult(entry.item_key, PhotoStatus.FAILED, folder.name, reason=reason)
    return PhotoResult(entry.item_key, PhotoStatus.MOVED, folder.name, [dst for _src, dst in moved])


def execute(
    plan: ExportPlan,
    confirmation: ExportConfirmation,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> ExportResult:
    """Move the plan's photos (contracts/export-layout.md, Safety 1–7)."""
    if not isinstance(confirmation, ExportConfirmation) or confirmation.plan_id != plan.id:
        raise ConfirmationMismatchError("the confirmation does not belong to this export plan")
    result = ExportResult()
    total = plan.photo_count
    if total == 0:
        return result
    plan.target.mkdir(parents=True, exist_ok=True)
    fs_move.cleanup_parts(plan.target)
    done = 0
    for folder in plan.folders:
        (plan.target / folder.name).mkdir(exist_ok=True)
        for sub in {e.subpath for e in folder.entries if e.subpath}:
            (plan.target / folder.name / sub).mkdir(exist_ok=True)
        for entry in folder.entries:
            if cancelled is not None and cancelled():
                result.cancelled = True
                return result
            result.photos.append(_move_photo(plan, folder, entry))
            done += 1
            if progress is not None:
                progress(done, total)
    return result
