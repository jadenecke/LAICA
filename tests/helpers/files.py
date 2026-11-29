"""Helpers for building temporary photo folders in tests."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from pathlib import Path

from laica.core.formats import role_for
from laica.core.models import FileRole, ImageFile, Item
from tests.helpers.raw_fixtures import ExifInfo, make_dng, write_jpeg


def touch_files(folder: Path, names: Iterable[str], size: int = 16) -> list[Path]:
    """Create dummy files (content = name, padded) — only names and extensions matter."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in names:
        p = folder / name
        p.write_bytes((name.encode() * (size // max(len(name), 1) + 1))[:size])
        paths.append(p)
    return paths


def make_real_pair(folder: Path, base: str, exif: ExifInfo | None = None,
                   jpeg_size: tuple[int, int] = (640, 427)) -> tuple[Path, Path]:
    """A real JPEG + DNG pair that previews and metadata code can decode."""
    folder.mkdir(parents=True, exist_ok=True)
    jpg = write_jpeg(folder / f"{base}.JPG", *jpeg_size, exif=exif or ExifInfo())
    dng = make_dng(folder / f"{base}.DNG", exif=exif or ExifInfo())
    return jpg, dng


def hash_tree(folder: Path) -> dict[str, str]:
    """Map relative path → sha256 for every file under ``folder`` (unchanged-on-disk checks)."""
    result = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            result[str(p.relative_to(folder))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return result


def item_from_files(folder: Path, base_key: str) -> Item:
    """Build an Item from the files in ``folder`` whose base name matches (no scanner needed)."""
    files = []
    for p in sorted(folder.iterdir()):
        role = role_for(p.name)
        if role is None:
            continue
        stem = p.name.split(".")[0].lower()
        if stem != base_key:
            continue
        st = p.stat()
        sidecar_of = None
        if role is FileRole.SIDECAR and p.name.count(".") >= 2:
            sidecar_of = p.name[: -len(p.suffix)]
        files.append(ImageFile(p.name, role, st.st_size, st.st_mtime_ns, sidecar_of))
    return Item(base_key=base_key, display_name=base_key.upper(), files=files)
