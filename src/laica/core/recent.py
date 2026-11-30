"""Recently opened folders (feature 002 US5, research H9, data-model.md RecentFolders). No Qt.

Stored as JSON in the ``recent.folders`` preference: a list of ``{"path", "opened"}``, most
recent first, at most ``MAX_RECENT``. Folders are compared by a key function (the session store's
folder key), so the same folder spelled differently is listed once.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

MAX_RECENT = 10


@dataclass(frozen=True)
class RecentFolder:
    path: str
    opened: str  # ISO 8601


def parse(text: str | None) -> list[RecentFolder]:
    """Entries from the stored JSON; anything malformed is skipped."""
    if not text:
        return []
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    out = []
    for entry in data:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str) and isinstance(entry.get("opened"), str):
            out.append(RecentFolder(entry["path"], entry["opened"]))
    return out[:MAX_RECENT]


def serialise(entries: Sequence[RecentFolder]) -> str:
    return json.dumps([{"path": e.path, "opened": e.opened} for e in entries])


def add(entries: Sequence[RecentFolder], path: str, opened: datetime,
        key: Callable[[str], str] = str) -> list[RecentFolder]:
    k = key(path)
    rest = [e for e in entries if key(e.path) != k]
    return [RecentFolder(path, opened.isoformat(timespec="seconds")), *rest][:MAX_RECENT]


def remove(entries: Sequence[RecentFolder], path: str, key: Callable[[str], str] = str) -> list[RecentFolder]:
    k = key(path)
    return [e for e in entries if key(e.path) != k]
