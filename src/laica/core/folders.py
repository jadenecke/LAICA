"""Subfolders of an opened folder (feature 012, contracts/folder-order.md).

Pure helpers: a photo's folder is the directory part of its relative key or file name
(POSIX separators, "" for the opened folder's own photos). Folders are ordered with the own photos
first, then depth first, siblings in natural order (``Card2`` before ``Card10``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import Enum


class Scope(Enum):
    """What a scan lists (feature 012, data-model.md Scope)."""

    TREE = "tree"  # the folder and all its subfolders
    TOP = "top"  # the folder's own photos only; stored subfolder photos are left untouched


def is_added(key_or_name: str) -> bool:
    """A photo of an added folder (feature 016): its key and file names are absolute paths."""
    return key_or_name.startswith("/") or (len(key_or_name) > 2 and key_or_name[1] == ":" and key_or_name[2] == "/")


def root_key(path: str) -> str:
    """How an added folder's path appears at the start of its photos' keys (case-folded, POSIX)."""
    return path.rstrip("/").lower()


def in_scope(key: str, scope: Scope, roots: Iterable[str] = ()) -> bool:
    """Whether a stored photo belongs to what is opened (subfolder photos have a "/" in their key).

    Feature 016: a photo of an added folder belongs only while that folder is part of the session
    and available (``roots``: ``root_key`` of each); with ``scope`` TOP only its folder's own photos.
    """
    if is_added(key):
        for r in roots:
            if key.startswith(r + "/"):
                return scope is Scope.TREE or "/" not in key[len(r) + 1:]
        return False
    return scope is Scope.TREE or "/" not in key


class FolderBoundaryError(ValueError):
    """Feature 012 (contracts/folder-order.md): an edit would put photos of two folders into one
    group or stack; nothing changes."""


HEADING_SEP = " › "
_DIGITS = re.compile(r"(\d+)")


def subfolder_of(name: str) -> str:
    """Directory part of a relative key or file name (``"B/C/IMG_1.JPG"`` → ``"B/C"``)."""
    i = name.rfind("/")
    return name[:i] if i >= 0 else ""


def natural_key(part: str) -> tuple[tuple[int, int | str], ...]:
    """Natural sort key of one name: digit runs compare as numbers, text case-insensitively."""
    out: list[tuple[int, int | str]] = []
    for i, piece in enumerate(_DIGITS.split(part)):
        if not piece:
            continue
        out.append((0, int(piece)) if i % 2 else (1, piece.casefold()))
    return tuple(out)


def folder_order_key(path: str) -> tuple[tuple[tuple[tuple[int, int | str], ...], str], ...]:
    """Order of a folder (data-model.md Subfolder.order_key): "" first, then depth first,
    siblings in natural order, ties by the exact name."""
    if not path:
        return ()
    if is_added(path):  # added folders (feature 016) come after the opened folder's own tree
        return ((((2, ""),), ""), *((natural_key(p), p) for p in path.split("/") if p))
    return tuple((natural_key(p), p) for p in path.split("/"))


def heading_name(path: str, root_name: str = "") -> str:
    """Heading text of a folder (data-model.md Subfolder.name): its relative path with " › "."""
    return HEADING_SEP.join(path.split("/")) if path else root_name


def folder_labels(paths: Iterable[str]) -> dict[str, str]:
    """Name part of each subfolder for group names (data-model.md Folder label.label).

    The last path part; the whole path with " › " when another folder has the same last part
    (case-insensitive). The opened folder's own photos ("") get no label.
    """
    subs = sorted({p for p in paths if p}, key=folder_order_key)
    last: dict[str, int] = {}
    for p in subs:
        k = p.rsplit("/", 1)[-1].casefold()
        last[k] = last.get(k, 0) + 1
    labels = {}
    for p in subs:
        part = p.rsplit("/", 1)[-1]
        labels[p] = heading_name(p) if last[part.casefold()] > 1 else part
    return labels
