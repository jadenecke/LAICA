"""Exact duplicates (feature 015, contracts/duplicates.md).

Pure: candidates from file sizes and the thumbnails' colour grids (no file is read), duplicate sets from
content hashes of the stored image data, and the original of each set (the most complete copy).
The hashes themselves are computed by ``decode_pool.content_hash_task``.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

from laica.core.folders import folder_order_key
from laica.core.models import FileRole, Item, ShotInfo
from laica.core.similarity import Descriptor

GRID_BITS = 6  # orientation-free grid hash: bits that may differ before the grids are compared
# Mean difference (0–255 Lab levels) of two copies' grids at most. Measured on testdata/mixed
# (2026-12-18): copies 0.00 (byte copy) to 0.08 (orientation tag removed), a RAW file's embedded
# preview against its own JPEG ≤ 0.12; different photos ≥ 0.15 even for tripod brackets.
GRID_DIFF = 0.14
KINDS = ("raw", "jpeg")
GRID_CELLS = 8


def _dims(it: Item) -> frozenset[int] | None:
    """Image dimensions without orientation (a copy without its orientation tag is the same picture)."""
    if not it.full_width or not it.full_height:
        return None
    return frozenset((it.full_width, it.full_height))


def _popcount(x: np.ndarray) -> np.ndarray:
    x = x - ((x >> np.uint64(1)) & np.uint64(0x5555555555555555))
    x = (x & np.uint64(0x3333333333333333)) + ((x >> np.uint64(2)) & np.uint64(0x3333333333333333))
    x = (x + (x >> np.uint64(4))) & np.uint64(0x0F0F0F0F0F0F0F0F)
    return (x * np.uint64(0x0101010101010101)) >> np.uint64(56)


def stored_grid(d: Descriptor, orientation: int) -> NDArray[np.float32]:
    """The descriptor's 8 × 8 colour grid turned back to how the image is stored (the descriptor
    shows it as displayed, EXIF ``orientation`` applied), so copies with and without an
    orientation tag compare equal."""
    g = np.frombuffer(d.grid, dtype=np.uint8).astype(np.float32).reshape(GRID_CELLS, GRID_CELLS, 3)
    undo = {2: lambda a: a[:, ::-1], 3: lambda a: np.rot90(a, 2), 4: lambda a: a[::-1, :],
            5: lambda a: a.transpose(1, 0, 2), 6: lambda a: np.rot90(a, 1), 7: lambda a: np.rot90(a.transpose(1, 0, 2), 2),
            8: lambda a: np.rot90(a, -1)}
    fn = undo.get(orientation)
    return np.ascontiguousarray(fn(g)) if fn is not None else g


def _grid_bits(g: NDArray[np.float32]) -> int:
    lum = g[..., 0].flatten()
    bits = lum > np.median(lum)
    return int(sum(1 << i for i, b in enumerate(bits) if b))


def _union(parent: dict[str, str], a: str, b: str) -> None:
    ra, rb = _find(parent, a), _find(parent, b)
    if ra != rb:
        parent[rb] = ra


def _find(parent: dict[str, str], k: str) -> str:
    while parent.setdefault(k, k) != k:
        parent[k] = parent[parent[k]]
        k = parent[k]
    return k


def candidates(items: Sequence[Item], descriptors: Mapping[str, Descriptor | None]) -> list[list[str]]:
    """Sets of photos that may be copies of each other, from what LAICA already knows (no file is
    read): a JPEG of exactly the same size as another photo's JPEG (a byte copy), or the same image dimensions and the same colour grid once both are turned back to how
    the image is stored (a copy with other metadata)."""
    parent: dict[str, str] = {}
    by_size: dict[tuple[str, int], str] = {}
    for it in items:
        if it.missing:
            continue
        for f in it.jpeg_files:  # (uncompressed RAW files of one camera all have the same size)
            other = by_size.setdefault(("jpeg", f.size_bytes), it.base_key)
            if other != it.base_key:
                _union(parent, other, it.base_key)
    buckets: dict[frozenset[int], list[tuple[str, NDArray[np.float32]]]] = {}
    for it in items:
        d = descriptors.get(it.base_key)
        dims = _dims(it)
        if d is None or dims is None or it.missing:
            continue
        buckets.setdefault(dims, []).append((it.base_key, stored_grid(d, it.orientation)))
    for members in buckets.values():
        if len(members) < 2:
            continue
        keys = [k for k, _g in members]
        grids = np.stack([g for _k, g in members])
        bits = np.array([_grid_bits(g) for _k, g in members], dtype=np.uint64)
        for i in range(len(keys) - 1):
            near = np.nonzero(_popcount(bits[i + 1:] ^ bits[i]) <= GRID_BITS)[0] + i + 1
            if near.size == 0:
                continue
            diff = np.abs(grids[near] - grids[i]).mean(axis=(1, 2, 3))
            for j in near[diff <= GRID_DIFF]:
                _union(parent, keys[i], keys[int(j)])
    sets: dict[str, list[str]] = {}
    for k in list(parent):
        sets.setdefault(_find(parent, k), []).append(k)
    return [sorted(s) for s in sets.values() if len(s) > 1]


def _known_fields(shot: ShotInfo | None) -> int:
    if shot is None:
        return 0
    skip = {"evidence", "signature", "reader_version"}
    return sum(1 for f in dataclasses.fields(shot) if f.name not in skip
               and getattr(shot, f.name) not in (None, "", 0) and not hasattr(getattr(shot, f.name), "value"))


def completeness(it: Item) -> tuple[int, int, int, int]:
    """The larger, the more complete (the user's choice: a JPEG+RAW pair over a single file, then a
    real capture time and more camera information)."""
    raws = sum(1 for f in it.image_files if f.role is FileRole.RAW)
    return (len(it.image_files), raws, int(it.capture_time is not None and not it.capture_time_is_fallback),
            _known_fields(it.shot))


def original_order(it: Item) -> tuple[Any, ...]:
    """The smaller, the more likely the original: most complete first; among equally complete
    copies the earliest file date (copies are made later), then the opened folder's own photos and
    the folder order, then the file name."""
    oldest = min((f.mtime_ns for f in it.image_files), default=0)
    return (tuple(-v for v in completeness(it)), oldest, folder_order_key(it.subfolder),
            it.display_name.casefold(), it.base_key)


def same_picture(a: str, b: str, hashes: Mapping[tuple[str, str], str]) -> bool:
    """Every kind of file both photos have holds the same image data (and they share at least one).
    A camera bracket of one exposure (film simulations, white balance) has equal RAW data but
    different JPEGs: not the same picture."""
    common = [kind for kind in KINDS if (a, kind) in hashes and (b, kind) in hashes]
    return bool(common) and all(hashes[(a, kind)] == hashes[(b, kind)] for kind in common)


def duplicate_sets(groups: Iterable[Sequence[str]], hashes: Mapping[tuple[str, str], str]) -> list[list[str]]:
    """Within candidate sets: photos that are the same picture (``same_picture``)."""
    out: list[list[str]] = []
    for keys in groups:
        parent = {k: k for k in keys}
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                if same_picture(a, b, hashes):
                    _union(parent, a, b)
        sets: dict[str, list[str]] = {}
        for k in keys:
            sets.setdefault(_find(parent, k), []).append(k)
        out.extend(sorted(s) for s in sets.values() if len(s) > 1)
    return out


def copies(sets: Iterable[Sequence[str]], items: Mapping[str, Item]) -> dict[str, str]:
    """``copy → original`` for every duplicate set (``original_order``)."""
    out: dict[str, str] = {}
    for keys in sets:
        members = [k for k in keys if k in items]
        if len(members) < 2:
            continue
        original = min(members, key=lambda k: original_order(items[k]))
        out.update({k: original for k in members if k != original})
    return out
