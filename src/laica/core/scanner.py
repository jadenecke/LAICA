"""Folder scanning and JPG+RAW pairing (contracts/core-api.md, FR-002/FR-003).

Reads directory entries and ``stat`` only; no image I/O.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePath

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


def scan_folder(folder: Path) -> list[Item]:
    """List the top level of ``folder`` and group supported files into items."""
    folder = Path(folder)
    try:
        if not folder.is_dir():
            raise FolderUnavailableError(f"not a folder: {folder}")
        entries = list(os.scandir(folder))
    except FolderUnavailableError:
        raise
    except OSError as exc:
        raise FolderUnavailableError(str(exc)) from exc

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
                sidecar_of = image_names.get(tied.lower(), tied)
            files.append(ImageFile(entry.name, role, st.st_size, st.st_mtime_ns, sidecar_of))
        if not any(f.is_image for f in files):
            continue
        files.sort(key=lambda f: (f.role is FileRole.SIDECAR, f.name.lower()))
        jpegs = sorted((f for f in files if f.role is FileRole.JPEG), key=lambda f: f.name.lower())
        raws = sorted((f for f in files if f.role is FileRole.RAW), key=lambda f: f.name.lower())
        first = jpegs[0] if jpegs else raws[0]
        items.append(Item(base_key=key, display_name=_split(first.name)[0], files=files))
    return items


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
