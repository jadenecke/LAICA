"""Folder trees of synthetic photos for feature 012 (subfolders)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from tests.helpers.raw_fixtures import ExifInfo, make_dng, write_jpeg

START = datetime(2026, 5, 17, 14, 30, 5)


@dataclass(frozen=True)
class Shot:
    """One photo of a tree: its relative base path and how it is written."""

    path: str  # relative, without extension, e.g. "Card2/IMG_0001"
    time: datetime | None = START
    raw: bool = False  # also write a DNG next to the JPEG
    orientation: int = 1
    color: tuple[int, int, int] = (90, 140, 200)


def make_tree(root: Path, shots: list[Shot], sidecars: Mapping[str, str] | None = None) -> Path:
    """Write every shot (JPEG, plus DNG when ``raw``) below ``root``; ``sidecars`` maps a relative
    file name to its text."""
    root.mkdir(parents=True, exist_ok=True)
    for s in shots:
        target = root / s.path
        target.parent.mkdir(parents=True, exist_ok=True)
        exif = replace(ExifInfo(), capture_time=s.time, orientation=s.orientation)
        write_jpeg(target.with_name(target.name + ".JPG"), 96, 64, exif=exif, color=s.color)
        if s.raw:
            make_dng(target.with_name(target.name + ".DNG"), 96, 64, exif=exif)
    for name, text in (sidecars or {}).items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


def series(folder: str, n: int, start: datetime = START, step_s: float = 2.0, prefix: str = "IMG_",
           first: int = 1, **kwargs: object) -> list[Shot]:
    """``n`` shots in ``folder`` ("" = the root), ``step_s`` seconds apart."""
    base = f"{folder}/" if folder else ""
    return [Shot(f"{base}{prefix}{first + i:04d}", start + timedelta(seconds=i * step_s), **kwargs)  # type: ignore[arg-type]
            for i in range(n)]


def quickstart_tree(root: Path) -> Path:
    """The tree of specs/012-subfolders/quickstart.md: 3 own photos, Card2 (5), Card10 (5),
    Card10/Detail (2), plus .hidden (2) and @eaDir (2), which are never listed."""
    shots = (series("", 3, START - timedelta(hours=1))
             + series("Card2", 5, START)
             + series("Card10", 5, START + timedelta(seconds=1))  # the same minute as Card2
             + series("Card10/Detail", 2, START + timedelta(minutes=10))
             + series(".hidden", 2)
             + series("@eaDir", 2))
    return make_tree(root, shots)
