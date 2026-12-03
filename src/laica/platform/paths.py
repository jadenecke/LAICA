"""Per-user directories and folder path normalisation."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import platformdirs

APP_NAME = "LAICA"


def app_data_dir() -> Path:
    override = os.environ.get("LAICA_DATA_DIR")
    path = Path(override) if override else Path(platformdirs.user_data_dir(APP_NAME, appauthor=False))
    path.mkdir(parents=True, exist_ok=True)
    return path


def people_db_path() -> Path:
    """The people database (feature 005): face data of all folders, only in the user data dir."""
    return app_data_dir() / "people.sqlite3"


def app_cache_dir() -> Path:
    override = os.environ.get("LAICA_CACHE_DIR")
    path = Path(override) if override else Path(platformdirs.user_cache_dir(APP_NAME, appauthor=False))
    path.mkdir(parents=True, exist_ok=True)
    return path


@lru_cache(maxsize=256)
def _is_case_insensitive(directory: str) -> bool:
    """Probe whether ``directory`` lives on a case-insensitive filesystem."""
    p = Path(directory)
    name = p.name
    swapped = name.swapcase()
    if not name or swapped == name:
        # No letters to probe in this component; look at the parent instead.
        parent = p.parent
        return parent != p and _is_case_insensitive(str(parent))
    try:
        return (p.parent / swapped).exists() and os.path.samefile(p, p.parent / swapped)
    except OSError:
        return False


def normalise_folder_path(folder: str | os.PathLike[str]) -> str:
    """Key for a folder session (data-model.md FolderSession.folder_path).

    Absolute and resolved; case-folded on case-insensitive filesystems so that ``/Photos`` and
    ``/photos`` map to the same session.
    """
    resolved = Path(folder).expanduser().resolve()
    text = str(resolved)
    if os.name == "nt" or _is_case_insensitive(text):
        text = text.casefold()
    return text
