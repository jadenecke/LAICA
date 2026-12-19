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
from datetime import UTC, date, datetime
from enum import StrEnum
from functools import partial
from pathlib import Path

from laica.core import xmp_sidecar
from laica.core.edits import display_size
from laica.core.finalize import ConfirmationMismatchError
from laica.core.folders import folder_order_key
from laica.core.grouping import Grouping
from laica.core.imagetypes import stack_name
from laica.core.models import (
    NO_EDIT,
    FileRole,
    FolderSession,
    ImageFile,
    Item,
    Mark,
    PhotoEdit,
    Stack,
)
from laica.platform import fs_move

SINGLES = "Singles"
NAME_MAX = 120
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.IGNORECASE)

__all__ = [
    "SINGLES", "ConfirmationMismatchError", "ExportConfirmation", "ExportEntry", "ExportFolder", "ExportPlan",
    "ExportResult", "ExportTargetError", "PhotoResult", "PhotoStatus", "check_target", "default_target",
    "execute", "highest_number", "plan_export", "prefixed", "sanitise_folder_name",
]


class ExportTargetError(ValueError):
    """The target folder cannot be used (e.g. it is the source folder or inside it)."""


class PhotoStatus(StrEnum):
    MOVED = "MOVED"
    SKIPPED_CHANGED = "SKIPPED_CHANGED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class ExportExtra:
    """Feature 017 (data-model.md ExportExtra): a file the export writes next to a photo's files."""

    kind: str  # "jpg" (the cropped picture, from the photo's JPEG) | "xmp" (sidecar with the crop)
    name: str
    estimated_bytes: int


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
    number: int | None = None  # feature 009: its running number when the names carry the prefix
    extras: tuple[ExportExtra, ...] = ()  # feature 017: cropped JPEG, XMP sidecar
    edit: PhotoEdit = NO_EDIT
    orientation: int = 1
    notes: tuple[str, ...] = ()

    @property
    def size_bytes(self) -> int:
        return sum(f.size_bytes for f in self.files)

    @property
    def extra_bytes(self) -> int:
        return sum(x.estimated_bytes for x in self.extras)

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
    prefix: bool = False  # feature 009: "<date>_<number>_<name>" (contracts/export-names.md)
    first_number: int = 1  # 1 + the highest number already in the target
    flat: bool = False  # feature 017: everything in the target itself (one folder named "")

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
        return sum(f.size_bytes for f in self.folders) + self.extra_bytes

    @property
    def extra_bytes(self) -> int:
        """Feature 017: estimated size of the files the export writes (cropped JPEGs, sidecars)."""
        return sum(e.extra_bytes for f in self.folders for e in f.entries)

    def extras_count(self, kind: str) -> int:
        return sum(1 for f in self.folders for e in f.entries for x in e.extras if x.kind == kind)


@dataclass
class PhotoResult:
    item_key: str
    status: PhotoStatus
    folder: str
    targets: list[Path] = field(default_factory=list)
    reason: str = ""
    extra_errors: list[str] = field(default_factory=list)  # feature 017: extras that failed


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


_NUMBERED = re.compile(r"^\d{4}-\d{2}-\d{2}_(\d{4,})_")


def prefixed(name: str, day: date, number: int) -> str:
    """``DSCF1234.RAF`` → ``2026-06-01_0001_DSCF1234.RAF`` (contracts/export-names.md)."""
    return f"{day:%Y-%m-%d}_{number:04d}_{name}"


def highest_number(target: Path) -> int:
    """The highest prefix number in ``target`` and two folder levels below it (0 if none).

    Read only. Levels: the export folder, its group folders, their stack sub-folders.
    """
    best = 0
    level = [target]
    for _depth in range(3):
        below: list[Path] = []
        for folder in level:
            try:
                with os.scandir(folder) as it:
                    for e in it:
                        m = _NUMBERED.match(e.name)
                        if m is not None:
                            best = max(best, int(m.group(1)))
                        if e.is_dir(follow_symlinks=False):
                            below.append(Path(e.path))
            except OSError:
                continue
        level = below
    return best


def _capture_day(it: Item) -> date:
    if it.capture_time is not None:
        return it.capture_time.date()
    newest = max((f.mtime_ns for f in it.files), default=0)
    return datetime.fromtimestamp(newest / 1e9).date()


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


def check_target(source: Path, target: Path, total_bytes: int, extra_bytes: int = 0) -> list[str]:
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
    else:
        # Moves within one drive need no space; files LAICA writes (feature 017) always do.
        needed = extra_bytes if fs_move.same_volume(source, base) else total_bytes
        try:
            free = shutil.disk_usage(base).free if needed else None
        except OSError:
            free = None
        if free is not None and free < needed:
            problems.append(f"Not enough free space on the target drive ({free / 1e9:.1f} GB free, "
                            f"{needed / 1e9:.1f} GB needed).")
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
                stack_names: Mapping[str, str] | None = None, only: frozenset[str] | None = None,
                prefix: bool = False, flat: bool = False) -> ExportPlan:
    """Which kept photo goes where (contracts/export-layout.md). Reads the target, writes nothing.

    ``names`` overrides group names by group id (edited in the overview). ``stacks`` (feature 004)
    puts each stack with two or more kept frames into a sub-folder of its group's folder;
    ``stack_names`` overrides the kind part of a stack's sub-folder name by stack id.
    ``only`` (feature 009) limits the plan to those items, e.g. one group; ``None`` = all.
    ``prefix`` (feature 009) names the files ``<date>_<number>_<name>``: one running number for
    the export folder, in capture order, after the highest number already there.
    ``flat`` (feature 017) puts every photo into the target itself (one folder named ""), without
    group or stack sub-folders. A cropped photo gets a ``_crop.jpg`` (from its JPEG) and, with a RAW file, an XMP
    sidecar (``ExportEntry.extras``, contracts/export-extras.md).
    """
    target = Path(target)
    if _inside(target, session.folder_path) or any(_inside(target, r) for r in session.roots):
        raise ExportTargetError("the export folder must not be the source folder or inside it")
    names = names or {}
    items = {it.base_key: it for it in session.items
             if not it.missing and (only is None or it.base_key in only)}
    kept = {k for k, it in items.items() if it.mark is Mark.KEEP}
    first_number = highest_number(target) + 1 if prefix else 1
    # Gallery order: the subfolder first (feature 012), then capture time.
    by_folder = grouping.by_folder  # feature 015: no folder order when folders are not separated
    order = sorted(kept, key=lambda k: (folder_order_key(items[k].subfolder) if by_folder else (),
                                        items[k].capture_time is None,
                                        items[k].capture_time or datetime.min, items[k].display_name.lower(), k))
    number_of = {k: first_number + i for i, k in enumerate(order)} if prefix else {}

    # Group the kept photos: own folder for groups of two or more members, Singles otherwise.
    buckets: list[tuple[str, str | None, list[str], list[str]]] = []  # (name, group id, ids, keys)
    singles: list[str] = []
    single_ids: list[str] = []
    placed: set[str] = set()
    stack_of = {k: st.id for st in stacks for k in st.members}
    sub_of = {} if flat else _stack_folder_names(stacks, session, kept, stack_names or {})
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
            number = number_of.get(key)
            day = _capture_day(it) if number is not None else None
            # The file's own name: photos of subfolders are exported flat (feature 012).
            own = [f.name.rsplit("/", 1)[-1] for f in files]
            base = [prefixed(n, day, number) if day is not None and number is not None else n
                    for n in own]
            n = 1
            while any(_with_suffix(b, n).lower() in taken for b in base):
                n += 1
            target_names = tuple(_with_suffix(b, n) for b in base)
            taken.update(t.lower() for t in target_names)
            extras, notes = _plan_extras(it, files, target_names, taken)
            entries.append(ExportEntry(key, it.display_name, files, target_names, group_name, it.mark, it.rating,
                                       sub or None, number, extras, it.edit, it.orientation, notes))
        folders.append(ExportFolder(final, tuple(ids), tuple(entries), exists, final != name))

    if flat:  # feature 017: one folder, the target itself, in gallery order
        if order:
            make_folder("", "", [g.id for g in grouping.groups], order, "")
        buckets, singles = [], []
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
    return ExportPlan(uuid.uuid4().hex, session.folder_path, target, tuple(folders), unmarked, datetime.now(UTC),
                      prefix, first_number, flat)


def _stem(name: str) -> str:
    i = name.rfind(".")
    return name[:i] if i > 0 else name


def _plan_extras(it: Item, files: tuple[ImageFile, ...], names: tuple[str, ...],
                 taken: set[str]) -> tuple[tuple[ExportExtra, ...], tuple[str, ...]]:
    """Feature 017: ``_crop.jpg`` from the photo's JPEG and an XMP sidecar for its RAW file, for a
    cropped photo (a RAW-only photo gets the sidecar only: no RAW development); the names join
    ``taken``. A sidecar name already taken is skipped (it must keep the RAW's name)."""
    if it.edit.crop is None:
        return (), ()
    images = [(f, n) for f, n in zip(files, names, strict=True) if f.is_image]
    if not images:
        return (), ()
    extras: list[ExportExtra] = []
    notes: list[str] = []
    jpeg = next(((f, name) for f, name in images if f.role is FileRole.JPEG), None)
    if jpeg is not None:
        full_w, full_h = it.full_width or 1, it.full_height or 1
        w, h = display_size(full_w, full_h, it.edit)
        size = int(jpeg[0].size_bytes * min(1.0, (w * h) / (full_w * full_h)) * 1.3) + 65536
        base, n = f"{_stem(jpeg[1])}_crop", 1

        def jpg_name(n: int) -> str:
            return f"{base} ({n}).jpg" if n > 1 else f"{base}.jpg"

        while jpg_name(n).lower() in taken:
            n += 1
        name = jpg_name(n)
        taken.add(name.lower())
        extras.append(ExportExtra("jpg", name, size))
    raw = next((name for f, name in images if f.role is FileRole.RAW), None)
    if raw is not None:
        xmp = f"{_stem(raw)}.xmp"
        if xmp.lower() in taken:
            notes.append(f"no crop sidecar: {xmp} is already there")
        else:
            taken.add(xmp.lower())
            extras.append(ExportExtra("xmp", xmp, 2048))
    return tuple(extras), tuple(notes)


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


# Feature 017: writes the cropped picture of ``entry`` (whose files are now at ``sources``) to the
# given path as JPEG. Injected by the UI (rendering is imaging work; core stays free of it).
Renderer = Callable[[ExportEntry, list[Path], Path], None]


def _write_extras(plan: ExportPlan, folder: ExportFolder, entry: ExportEntry, result: PhotoResult,
                  render: Renderer | None) -> None:
    """After the photo's files were moved: its cropped JPEG and sidecar (contracts/export-extras.md).
    A failure is reported on the photo; the move is never undone."""
    dest = plan.target / folder.name / entry.subpath
    for extra in entry.extras:
        path = dest / extra.name
        try:
            if extra.kind == "xmp":
                xmp_sidecar.write(path, xmp_sidecar.packet(entry.edit, entry.orientation, entry.rating))
            elif render is not None:
                images = [t for t, f in zip(result.targets, entry.files, strict=False) if f.is_image]
                fs_move.write_new(path, partial(render, entry, images))
            else:
                continue
            result.targets.append(path)
        except Exception as exc:  # noqa: BLE001 - reported per photo, the export goes on
            result.extra_errors.append(f"{extra.name}: {getattr(exc, 'strerror', None) or exc}")


def execute(
    plan: ExportPlan,
    confirmation: ExportConfirmation,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    render: Renderer | None = None,
) -> ExportResult:
    """Move the plan's photos (contracts/export-layout.md, Safety 1–7); feature 017: then write
    their extras (``render`` makes the cropped JPEGs; without it they are skipped)."""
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
        if folder.name:
            (plan.target / folder.name).mkdir(exist_ok=True)
        for sub in {e.subpath for e in folder.entries if e.subpath}:
            (plan.target / folder.name / sub).mkdir(exist_ok=True)
        for entry in folder.entries:
            if cancelled is not None and cancelled():
                result.cancelled = True
                return result
            moved = _move_photo(plan, folder, entry)
            if moved.status is PhotoStatus.MOVED and entry.extras:
                _write_extras(plan, folder, entry, moved, render)
            result.photos.append(moved)
            done += 1
            if progress is not None:
                progress(done, total)
    return result
