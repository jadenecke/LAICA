"""Trace checks for anonymous mode (feature 013, contracts/trace-guarantees.md).

Snapshots of LAICA's data and cache folders (path → SHA-256), their differences, and a byte search
for text that must not appear there (the folder path, photo names).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from pathlib import Path

ALLOWED = ("models/", "coreml/")  # model files hold no shoot data (FR-006)


def snapshot(dirs: Sequence[Path]) -> dict[str, str]:
    out: dict[str, str] = {}
    for d in dirs:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*")):
            if p.is_file():
                out[f"{d.name}/{p.relative_to(d).as_posix()}"] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def diff(before: dict[str, str], after: dict[str, str], allowed: Iterable[str] = ALLOWED) -> list[str]:
    """Paths added, removed or changed, apart from the allowed prefixes (inside each folder)."""
    allowed = tuple(allowed)
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    return sorted(k for k in changed if not k.split("/", 1)[-1].startswith(allowed))


def contains(dirs: Sequence[Path], needles: Iterable[str]) -> list[tuple[str, str]]:
    """(file, needle) for every needle found in any file (UTF-8 and UTF-16-LE)."""
    found = []
    pats = [(n, [n.encode(), n.encode("utf-16-le")]) for n in needles if n]
    for d in dirs:
        if not d.exists():
            continue
        for p in d.rglob("*"):
            if not p.is_file():
                continue
            data = p.read_bytes()
            for n, forms in pats:
                if any(f in data for f in forms):
                    found.append((p.as_posix(), n))
    return found
