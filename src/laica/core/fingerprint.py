"""Photo fingerprints and matching for moved folders (research R16, FR-017a).

The fingerprint is a SHA-256 over the EXIF identity tuple
``(make, model, body_serial, DateTimeOriginal, SubSecTimeOriginal, shutter_count)``. The file name
is *not* part of it, so renamed files still match; names are only used to tell apart photos whose
EXIF values are identical. Without a capture time, the fallback is base name + size.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime

from laica.core.models import Fingerprint, Item, ItemMetadata, StoredItem

_MAX_TIME = datetime.max


def _norm(value: str | None) -> str:
    return " ".join((value or "").split()).casefold()


def _digest(parts: tuple[str, ...]) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def fingerprint(meta: ItemMetadata, item: Item) -> Fingerprint:
    if meta.capture_time is None or meta.is_fallback:
        return Fingerprint(_digest(("name", item.base_key, str(item.largest_image_size))), True)
    parts = (
        _norm(meta.make),
        _norm(meta.model),
        _norm(meta.body_serial),
        meta.capture_time.replace(microsecond=0).isoformat(),
        _norm(meta.subsec),
        _norm(meta.shutter_count),
    )
    return Fingerprint(_digest(parts), False)


def match_items(new: Sequence[Item], old: Sequence[StoredItem]) -> dict[str, str]:
    """Pair new items with stored items of an earlier session: new base_key → old base_key.

    Identical fingerprints are paired by base name first, then the leftovers in capture order.
    A fallback fingerprint only matches if the stored size matches too. Deterministic.
    """
    old_by_fp: dict[str, list[StoredItem]] = defaultdict(list)
    for o in old:
        if o.fingerprint:
            old_by_fp[o.fingerprint].append(o)
    new_by_fp: dict[str, list[Item]] = defaultdict(list)
    for n in new:
        if n.fingerprint and not n.missing:
            new_by_fp[n.fingerprint].append(n)

    result: dict[str, str] = {}
    for fp in sorted(new_by_fp):
        candidates = old_by_fp.get(fp)
        if not candidates:
            continue
        news = sorted(new_by_fp[fp], key=lambda it: (it.capture_time or _MAX_TIME, it.base_key))
        olds = sorted(candidates, key=lambda o: (o.capture_time or _MAX_TIME, o.base_key))
        if news[0].fingerprint_is_fallback:
            olds = [o for o in olds if o.fallback_size == news[0].largest_image_size]
        old_keys = {o.base_key for o in olds}
        used: set[str] = set()
        leftovers: list[Item] = []
        for n in news:
            if n.base_key in old_keys and n.base_key not in used:
                result[n.base_key] = n.base_key
                used.add(n.base_key)
            else:
                leftovers.append(n)
        free = [o for o in olds if o.base_key not in used]
        for n, o in zip(leftovers, free, strict=False):
            result[n.base_key] = o.base_key
    return result
