"""Every file and folder LAICA creates in its per-user folders, and deleting them all (reset).

LAICA writes only into its data folder and its cache folder (``platform/paths.py``). This module
lists what it created there by name — never "everything in the folder", because ``LAICA_DATA_DIR``
/ ``LAICA_CACHE_DIR`` may point to a folder that holds other files too; those are listed as not
LAICA's and never deleted. Anonymous datasets (feature 013) live where the user put them and are
recorded nowhere, so they are not listed.

Only this module removes these files (user request 2026-12-18), after the user typed the
confirmation word; it never touches photo folders.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from laica.platform.paths import app_cache_dir, app_data_dir

CONFIRM_WORD = "confirm"
_CHUNK = 1 << 20


@dataclass(frozen=True)
class AppFile:
    """One file or folder LAICA created (or found in its folders)."""

    path: Path
    title: str
    description: str
    size: int  # bytes (a folder: everything in it)
    ours: bool = True  # False: found in LAICA's folder but not created by LAICA (never deleted)
    model: bool = False  # downloaded AI models (can be kept when resetting)
    database: bool = False  # overwritten before removal
    companions: tuple[Path, ...] = ()  # a database's temporary files (-wal, -shm, -journal)


# (name, title, description, model, database); names inside the data or cache folder.
_DATA = (
    ("sessions.sqlite3", "Catalog", "Decisions, ratings, groups, analysis, descriptions, export log, "
     "settings, keyboard shortcuts and recent folders", False, True),
    ("people.sqlite3", "People", "Faces and named people of all folders", False, True),
    ("models", "Downloaded AI models", "Description models downloaded at your request (can be "
     "downloaded again)", True, False),
)
_CACHE = (
    ("thumbs-v1", "Thumbnail cache", "Small previews of your photos", False, False),
    ("coreml", "Compiled model cache", "Faster start of the AI models on this computer", False, False),
)
_SQLITE_COMPANIONS = ("-wal", "-shm", "-journal")


def _size(p: Path) -> int:
    try:
        if p.is_dir():
            return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
        return p.stat().st_size
    except OSError:
        return 0


def _entries(folder: Path, known: Iterable[tuple[str, str, str, bool, bool]]) -> list[AppFile]:
    out: list[AppFile] = []
    names: set[str] = set()
    for name, title, desc, model, db in known:
        p = folder / name
        extra = tuple(q for s in _SQLITE_COMPANIONS if (q := Path(f"{p}{s}")).exists()) if db else ()
        names.update([p.name, *(f"{p.name}{s}" for s in _SQLITE_COMPANIONS)])
        if p.exists() or extra:
            size = _size(p) + sum(_size(q) for q in extra)
            out.append(AppFile(p, title, desc, size, True, model, db, extra))
    if folder.is_dir():
        for q in sorted(folder.iterdir()):
            if q.name not in names and q.name != ".DS_Store":
                out.append(AppFile(q, q.name, "Not created by LAICA: kept", _size(q), ours=False))
    return out


def inventory() -> list[AppFile]:
    """What LAICA created in its data and cache folders, in that order, plus anything else found
    there (``ours=False``)."""
    return _entries(app_data_dir(), _DATA) + _entries(app_cache_dir(), _CACHE)


def folders() -> list[Path]:
    return [app_data_dir(), app_cache_dir()]


def _overwrite(path: Path) -> None:
    size = path.stat().st_size
    zeros = bytes(_CHUNK)
    with path.open("r+b") as f:
        left = size
        while left > 0:
            n = min(left, _CHUNK)
            f.write(zeros[:n])
            left -= n
        f.flush()
        os.fsync(f.fileno())


def delete_all(confirmation: str, *, keep_models: bool = False) -> list[str]:
    """Delete everything ``inventory`` marks as LAICA's (databases overwritten first); returns
    problems as text. Refuses unless ``confirmation`` is the confirmation word. Every database
    connection must be closed before."""
    if confirmation.strip().lower() != CONFIRM_WORD:
        raise PermissionError("not confirmed")
    problems: list[str] = []
    for f in inventory():
        if not f.ours or (keep_models and f.model):
            continue
        for path in (f.path, *f.companions):
            try:
                if path.is_dir():
                    shutil.rmtree(path)
                elif path.exists():
                    if f.database:
                        _overwrite(path)
                    path.unlink()
            except OSError as exc:
                problems.append(f"{path}: {exc}")
    for d in folders():  # the folders themselves, when nothing else is in them
        try:
            if d.is_dir() and not any(p.name != ".DS_Store" for p in d.iterdir()):
                shutil.rmtree(d)
        except OSError:
            pass
    return problems


def human_size(n: int) -> str:
    value = float(n)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{n} bytes"
