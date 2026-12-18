"""Folder scanning and JPG+RAW pairing (contracts/core-api.md, FR-002/FR-003).

Feature 012: the folder and all its subfolders (contracts/scan-rules.md); files pair within their
directory, and keys and file names are relative POSIX paths.

Reads directory entries and ``stat`` only; no image I/O.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePath

from laica.core.folders import folder_order_key, root_key
from laica.core.formats import role_for
from laica.core.models import FileRole, ImageFile, Item


class FolderUnavailableError(OSError):
    """The folder is missing, not a directory, or unreadable."""


@dataclass
class ScanDiff:
    added: list[Item] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[Item] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.added or self.removed or self.changed)


def _split(name: str) -> tuple[str, str | None]:
    """Return (base name, tied image file name) for a file name.

    ``IMG_1.JPG`` → (``IMG_1``, None); ``IMG_1.xmp`` → (``IMG_1``, None);
    ``IMG_1.CR3.xmp`` → (``IMG_1``, ``IMG_1.CR3``).
    """
    p = PurePath(name)
    if role_for(name) is FileRole.SIDECAR:
        inner = p.stem  # name without .xmp
        inner_role = role_for(inner)
        if inner_role in (FileRole.JPEG, FileRole.RAW):
            return PurePath(inner).stem, inner
        return inner, None
    return p.stem, None


# Feature 012 (contracts/scan-rules.md): folders never scanned, compared case-insensitively.
SKIPPED_FOLDERS = frozenset(n.casefold() for n in (
    "$RECYCLE.BIN", "System Volume Information", ".Trashes", ".Spotlight-V100", ".fseventsd",
    "@eaDir", "#recycle", "#snapshot", ".@__thumb", "lost+found",
))


@dataclass
class ScanResult:
    """A scan of a folder tree (feature 012, data-model.md Scan result)."""

    items: list[Item]
    directories: list[str] = field(default_factory=lambda: [""])  # relative, "" = the folder itself
    unreadable: list[str] = field(default_factory=list)
    over_limit: bool = False


def _skipped(entry: os.DirEntry[str]) -> bool:
    """Hidden, linked or system folders are never scanned (contracts/scan-rules.md)."""
    name = entry.name
    if name.startswith(".") or name.casefold() in SKIPPED_FOLDERS:
        return True
    try:
        if entry.is_symlink() or getattr(entry, "is_junction", lambda: False)():
            return True
        return not entry.is_dir(follow_symlinks=False)
    except OSError:
        return True


def _items_of(entries: list[os.DirEntry[str]], rel: str) -> list[Item]:
    """Group one directory's supported files into items (pairing within this directory only).

    ``rel`` is the directory relative to the opened folder ("" for the folder itself); file names
    and keys carry it as a POSIX prefix (data-model.md Item.base_key, Item.files[].name).
    """
    prefix = f"{rel}/" if rel else ""
    key_prefix = prefix.lower()
    groups: dict[str, list[tuple[os.DirEntry[str], FileRole, str | None]]] = {}
    for entry in entries:
        try:
            if not entry.is_file():
                continue
        except OSError:
            continue
        role = role_for(entry.name)
        if role is None:
            continue
        base, tied = _split(entry.name)
        if not base:
            continue
        groups.setdefault(base.lower(), []).append((entry, role, tied))

    items: list[Item] = []
    for key in sorted(groups):
        members = groups[key]
        image_names = {e.name.lower(): e.name for e, r, _ in members if r is not FileRole.SIDECAR}
        if not image_names:
            continue  # orphan sidecars never make up an item
        files: list[ImageFile] = []
        for entry, role, tied in members:
            try:
                st = entry.stat()
            except OSError:
                continue
            sidecar_of = None
            if role is FileRole.SIDECAR and tied is not None:
                sidecar_of = prefix + image_names.get(tied.lower(), tied)
            files.append(ImageFile(prefix + entry.name, role, st.st_size, st.st_mtime_ns, sidecar_of))
        if not any(f.is_image for f in files):
            continue
        files.sort(key=lambda f: (f.role is FileRole.SIDECAR, f.name.lower()))
        jpegs = sorted((f for f in files if f.role is FileRole.JPEG), key=lambda f: f.name.lower())
        raws = sorted((f for f in files if f.role is FileRole.RAW), key=lambda f: f.name.lower())
        first = jpegs[0] if jpegs else raws[0]
        display = _split(first.name.rsplit("/", 1)[-1])[0]
        items.append(Item(base_key=key_prefix + key, display_name=display, files=files))
    return items


def scan_tree(folder: Path, *, subfolders: bool = True, limit: int | None = None) -> ScanResult:
    """List ``folder`` (and, with ``subfolders``, every folder below it) and group supported files
    into items (contracts/scan-rules.md). Directory entries and ``stat`` only.

    With ``limit``, a tree with more photos than that stops early: ``over_limit`` is set and only
    the folder's own photos are returned (FR-014).
    """
    folder = Path(folder)
    try:
        if not folder.is_dir():
            raise FolderUnavailableError(f"not a folder: {folder}")
        entries = list(os.scandir(folder))
    except FolderUnavailableError:
        raise
    except OSError as exc:
        raise FolderUnavailableError(str(exc)) from exc

    own = _items_of(entries, "")
    result = ScanResult(list(own))
    if not subfolders:
        return result
    total = len(own)
    # Depth first, siblings in natural order (contracts/folder-order.md).
    stack = [(rel, path) for rel, path in _child_dirs(entries, "")]
    while stack:
        rel, path = stack.pop(0)
        try:
            children = list(os.scandir(path))
        except OSError:
            result.unreadable.append(rel)
            continue
        result.directories.append(rel)
        items = _items_of(children, rel)
        result.items.extend(items)
        total += len(items)
        if limit is not None and total > limit:
            return ScanResult(list(own), [""], result.unreadable, over_limit=True)
        stack[0:0] = _child_dirs(children, rel)
    return result


def _child_dirs(entries: list[os.DirEntry[str]], rel: str) -> list[tuple[str, str]]:
    dirs = [e for e in entries if not _skipped(e)]
    dirs.sort(key=lambda e: folder_order_key(e.name))
    return [(f"{rel}/{e.name}" if rel else e.name, e.path) for e in dirs]


def scan_added(root: Path, *, subfolders: bool = True, limit: int | None = None) -> ScanResult:
    """Feature 016: an added folder, with absolute file names and keys (so ``folder / f.name``
    still finds every file, and its photos keep their identity whatever folder is opened)."""
    root = Path(root).expanduser().resolve()
    result = scan_tree(root, subfolders=subfolders, limit=limit)
    base = root.as_posix().rstrip("/")
    key_base = root_key(base)
    items = []
    for it in result.items:
        files = [ImageFile(f"{base}/{f.name}", f.role, f.size_bytes, f.mtime_ns,
                           f"{base}/{f.sidecar_of}" if f.sidecar_of else None) for f in it.files]
        items.append(Item(base_key=f"{key_base}/{it.base_key}", display_name=it.display_name, files=files))
    dirs = [f"{base}/{d}" if d else base for d in result.directories]
    unreadable = [f"{base}/{d}" for d in result.unreadable]
    return ScanResult(items, dirs, unreadable, result.over_limit)


def scan_folder(folder: Path, *, subfolders: bool = True, limit: int | None = None) -> list[Item]:
    """The items of ``folder`` (and its subfolders); see ``scan_tree``."""
    return scan_tree(folder, subfolders=subfolders, limit=limit).items


def _signature(item: Item) -> frozenset[tuple[str, int, int]]:
    return frozenset((f.name, f.size_bytes, f.mtime_ns) for f in item.files)


def diff_scan(old: Sequence[Item], new: Sequence[Item]) -> ScanDiff:
    old_map = {it.base_key: it for it in old}
    new_map = {it.base_key: it for it in new}
    diff = ScanDiff()
    for key, it in new_map.items():
        before = old_map.get(key)
        if before is None:
            diff.added.append(it)
        elif _signature(before) != _signature(it):
            diff.changed.append(it)
    diff.removed = sorted(k for k in old_map if k not in new_map)
    return diff
