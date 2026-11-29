"""File extension → role mapping (data-model.md, Formats)."""

from __future__ import annotations

from pathlib import PurePath

from laica.core.models import FileRole

JPEG_EXTENSIONS = frozenset({".jpg", ".jpeg"})
RAW_EXTENSIONS = frozenset({
    ".cr2", ".cr3", ".nef", ".nrw", ".arw", ".srf", ".sr2",
    ".raf", ".orf", ".rw2", ".pef", ".dng",
})
SIDECAR_EXTENSIONS = frozenset({".xmp"})


def role_for(name: str | PurePath) -> FileRole | None:
    """Return the file's role from its extension (case-insensitive), or ``None`` if unsupported."""
    ext = PurePath(name).suffix.lower()
    if ext in JPEG_EXTENSIONS:
        return FileRole.JPEG
    if ext in RAW_EXTENSIONS:
        return FileRole.RAW
    if ext in SIDECAR_EXTENSIONS:
        return FileRole.SIDECAR
    return None


def is_raw(name: str | PurePath) -> bool:
    return role_for(name) is FileRole.RAW
