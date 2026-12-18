"""Anonymous datasets (feature 013, contracts/dataset-file.md).

An anonymous dataset is one SQLite file at a place the user chooses. It holds one folder's session
(the catalog schema), the people tables, and ``dataset_meta``, which identifies it. Nothing of it
is ever written to or read from the general catalog or the people database. This module creates,
identifies and deletes such files; the stores open them in their anonymous / embedded mode.

Only this module removes dataset files (``delete_dataset``), and only files it has identified as
anonymous LAICA datasets (user decision 2026-12-18, like the thumbnail cache's own folder); it
never touches photo folders or any other file.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from laica.platform.paths import normalise_folder_path

DATASET_KIND = "laica-anonymous-dataset"
FORMAT = 1
SUFFIX = ".laica"
META_SCHEMA = "CREATE TABLE IF NOT EXISTS dataset_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
# Thumbnails of the session (512 px JPEG, keyed like the disk cache): kept inside the dataset so a
# slow photo drive is read once, and they go with the dataset when it is deleted.
THUMB_SCHEMA = "CREATE TABLE IF NOT EXISTS dataset_thumb (key TEXT PRIMARY KEY, jpeg BLOB NOT NULL)"
THUMB_PREFIX = "dataset:"  # a thumbnail "cache directory" that means: this dataset file
_CHUNK = 1 << 20


class NotADatasetError(ValueError):
    """The file is not an anonymous LAICA dataset (or cannot be read as one)."""


@dataclass(frozen=True)
class DatasetIdentity:
    """What ``dataset_meta`` says about a dataset (data-model.md dataset_meta)."""

    path: Path
    format: int
    folder: Path
    created: str

    @property
    def newer(self) -> bool:
        """A newer format: open read-only (contracts/dataset-file.md)."""
        return self.format > FORMAT


def journal_path(path: Path) -> Path:
    """The rollback journal SQLite keeps next to the file during a write transaction."""
    return Path(f"{path}-journal")


def default_name(today: datetime | None = None) -> str:
    """A neutral file name: nothing about the folder (FR-001)."""
    day = (today or datetime.now()).strftime("%Y-%m-%d")
    return f"Anonymous dataset {day}{SUFFIX}"


def location_allowed(dataset: Path, folder: Path) -> bool:
    """False when the dataset would be inside the photo folder or below it (FR-011)."""
    d = Path(dataset).expanduser().resolve()
    f = Path(folder).expanduser().resolve()
    return f != d and f not in d.parents


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA secure_delete=ON")
    return conn


def create_dataset(path: Path, folder: Path, now: datetime | None = None) -> DatasetIdentity:
    """A new, empty dataset for ``folder`` at ``path``. An existing dataset there is deleted first
    (the caller has asked the user); nothing is ever merged. Any other existing file is refused
    (``NotADatasetError``): LAICA removes only its own datasets."""
    path = Path(path)
    if path.exists():
        delete_dataset(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    created = (now or datetime.now(UTC)).isoformat(timespec="seconds")
    conn = _connect(path)
    try:
        conn.execute(META_SCHEMA)
        conn.executemany("INSERT INTO dataset_meta(key, value) VALUES (?,?)",
                         [("kind", DATASET_KIND), ("format", str(FORMAT)),
                          ("folder", str(Path(folder).expanduser().resolve())), ("created", created)])
    finally:
        conn.close()
    return read_identity(path)


def _meta(path: Path, *, read_only: bool) -> dict[str, str]:
    conn = (sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True) if read_only
            else sqlite3.connect(path))
    try:
        return dict(conn.execute("SELECT key, value FROM dataset_meta").fetchall())
    finally:
        conn.close()


def read_identity(path: Path) -> DatasetIdentity:
    """The identity of a dataset file; ``NotADatasetError`` for anything else. Reads only."""
    path = Path(path)
    if not path.is_file():
        raise NotADatasetError(f"not a file: {path}")
    try:
        rows = _meta(path, read_only=True)
    except sqlite3.OperationalError as exc:
        if not journal_path(path).exists():
            raise NotADatasetError(str(exc)) from exc
        try:  # a crash left a journal: let SQLite roll it back (contracts/dataset-file.md)
            rows = _meta(path, read_only=False)
        except sqlite3.Error as exc2:
            raise NotADatasetError(str(exc2)) from exc2
    except sqlite3.Error as exc:
        raise NotADatasetError(str(exc)) from exc
    if rows.get("kind") != DATASET_KIND or "folder" not in rows:
        raise NotADatasetError("This is not an anonymous LAICA dataset")
    try:
        fmt = int(rows.get("format", "0"))
    except ValueError as exc:
        raise NotADatasetError("unknown dataset format") from exc
    return DatasetIdentity(path, fmt, Path(rows["folder"]), rows.get("created", ""))


def set_folder(path: Path, folder: Path) -> None:
    """The dataset's folder moved: record the new place and move every row of the old folder to
    it (catalog ``folder_path`` and people ``folder`` columns). Photos keep their relative keys, so
    they match again; nothing outside the dataset is consulted (contracts/dataset-file.md)."""
    ident = read_identity(Path(path))
    old_key, new_key = normalise_folder_path(ident.folder), normalise_folder_path(folder)
    conn = _connect(Path(path))
    try:
        conn.execute("PRAGMA foreign_keys=OFF")  # the folder key is the parent of every row
        conn.execute("BEGIN IMMEDIATE")
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}  # noqa: S608 - own schema
            for col in sorted(cols & {"folder_path", "folder"}):
                conn.execute(f"UPDATE {table} SET {col}=? WHERE {col}=?", (new_key, old_key))  # noqa: S608
        conn.execute("UPDATE dataset_meta SET value=? WHERE key='folder'",
                     (str(Path(folder).expanduser().resolve()),))
        conn.execute("COMMIT")
    finally:
        conn.close()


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


def delete_dataset(path: Path) -> None:
    """Overwrite the dataset (and a leftover journal) with zeros, then remove it (research A9).

    Refuses (``NotADatasetError``) unless ``path`` is an anonymous LAICA dataset. The caller has
    closed every connection to it. On SSDs and copy-on-write file systems the overwrite cannot
    guarantee that the old blocks are gone; the help text says so.
    """
    read_identity(Path(path))  # only LAICA's own datasets are ever removed
    for p in (Path(path), journal_path(Path(path))):
        if p.is_file():
            _overwrite(p)
            p.unlink()
