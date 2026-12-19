"""SQLite session store (contracts/session-store.md, research R8).

The application's own catalog of culling state, in the per-user data directory. Nothing is ever
written to the user's photo folders. Every mutating call is committed before it returns.
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from laica.core.anonymous import META_SCHEMA, THUMB_SCHEMA
from laica.core.folders import Scope, in_scope
from laica.core.models import (
    RESTORE_MATCH_THRESHOLD,
    SETTING_DEFAULTS,
    CropRect,
    DecisionChange,
    DecisionKind,
    FileRole,
    Fingerprint,
    FolderSession,
    Group,
    GroupOrigin,
    ImageFile,
    Item,
    ItemMetadata,
    Mark,
    PanoPair,
    PhotoEdit,
    RemovalPlan,
    RemovalResult,
    RestoreDecision,
    SessionMatch,
    ShotInfo,
    SortOrder,
    Stack,
    StackKind,
    StackOrigin,
    StoredItem,
    SuggestionState,
    SuggestionStatus,
    validate_mark,
    validate_rating,
)
from laica.core.similarity import Descriptor
from laica.platform.paths import normalise_folder_path

if TYPE_CHECKING:
    from laica.core.export import ExportPlan, ExportResult

SCHEMA_VERSION = 7

# Version 1 (features 001, 002). Version 2 (feature 003) only adds tables (_SCHEMA_V2), so a
# version-1 catalog is upgraded in place by creating them.
SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS folder_session (
    folder_path        TEXT PRIMARY KEY,
    sort_order         TEXT NOT NULL DEFAULT 'CAPTURE_TIME'
                       CHECK (sort_order IN ('CAPTURE_TIME','FILE_NAME')),
    last_selected_key  TEXT,
    restore_decision   TEXT NOT NULL DEFAULT 'NONE'
                       CHECK (restore_decision IN ('NONE','RESTORED','DECLINED')),
    restored_from      TEXT,
    opened_at          TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS item (
    folder_path   TEXT NOT NULL REFERENCES folder_session(folder_path) ON DELETE CASCADE,
    base_key      TEXT NOT NULL,
    mark          TEXT NOT NULL DEFAULT 'NONE' CHECK (mark IN ('NONE','KEEP','REJECT')),
    rating        INTEGER NOT NULL DEFAULT 0 CHECK (rating BETWEEN 0 AND 5),
    capture_time  TEXT,
    capture_time_is_fallback INTEGER NOT NULL DEFAULT 0,
    orientation   INTEGER NOT NULL DEFAULT 1,
    full_width    INTEGER,
    full_height   INTEGER,
    fingerprint   TEXT,
    fingerprint_is_fallback INTEGER NOT NULL DEFAULT 0,
    fallback_size INTEGER,
    missing       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (folder_path, base_key)
);

CREATE INDEX IF NOT EXISTS item_fingerprint ON item(fingerprint);

CREATE TABLE IF NOT EXISTS item_file (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    name         TEXT NOT NULL,
    role         TEXT NOT NULL CHECK (role IN ('JPEG','RAW','SIDECAR')),
    sidecar_of   TEXT,
    size_bytes   INTEGER NOT NULL,
    mtime_ns     INTEGER NOT NULL,
    PRIMARY KEY (folder_path, name),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS preference (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""

# Feature 003 (specs/003-photo-groups/data-model.md): groups, descriptors, export log.
_SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS photo_group (
    id           TEXT PRIMARY KEY,
    folder_path  TEXT NOT NULL REFERENCES folder_session(folder_path) ON DELETE CASCADE,
    name         TEXT,
    origin       TEXT NOT NULL CHECK (origin IN ('SUGGESTED','USER')),
    day          TEXT,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS photo_group_folder ON photo_group(folder_path);

CREATE TABLE IF NOT EXISTS group_member (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    group_id     TEXT NOT NULL REFERENCES photo_group(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS group_member_group ON group_member(group_id);

CREATE TABLE IF NOT EXISTS item_descriptor (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    signature    TEXT NOT NULL,
    version      INTEGER NOT NULL,
    phash        INTEGER NOT NULL,
    grid         BLOB NOT NULL,
    hist         BLOB NOT NULL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS export_log (
    folder_path  TEXT NOT NULL REFERENCES folder_session(folder_path) ON DELETE CASCADE,
    base_key     TEXT NOT NULL,
    target_path  TEXT NOT NULL,
    group_name   TEXT NOT NULL,
    mark         TEXT NOT NULL,
    rating       INTEGER NOT NULL,
    exported_at  TEXT NOT NULL
);
"""

# Feature 004 (specs/004-image-type-recognition/data-model.md): shots, stacks, dismissed
# suggestions, cached panorama shifts. Only new tables, so a v2 catalog upgrades in place.
_SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS item_shot (
    folder_path     TEXT NOT NULL,
    base_key        TEXT NOT NULL,
    signature       TEXT NOT NULL,
    reader_version  INTEGER NOT NULL,
    data            TEXT NOT NULL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stack (
    id           TEXT PRIMARY KEY,
    folder_path  TEXT NOT NULL REFERENCES folder_session(folder_path) ON DELETE CASCADE,
    kind         TEXT NOT NULL,
    origin       TEXT NOT NULL CHECK (origin IN ('CAMERA','SUGGESTED','CONFIRMED','USER')),
    cover        TEXT NOT NULL,
    created_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS stack_folder ON stack(folder_path);

CREATE TABLE IF NOT EXISTS stack_member (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    stack_id     TEXT NOT NULL REFERENCES stack(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS stack_member_stack ON stack_member(stack_id);

CREATE TABLE IF NOT EXISTS stack_dismissed (
    folder_path  TEXT NOT NULL REFERENCES folder_session(folder_path) ON DELETE CASCADE,
    members      TEXT NOT NULL,
    PRIMARY KEY (folder_path, members)
);

CREATE TABLE IF NOT EXISTS pano_pair (
    folder_path  TEXT NOT NULL REFERENCES folder_session(folder_path) ON DELETE CASCADE,
    a            TEXT NOT NULL,
    b            TEXT NOT NULL,
    signature_a  TEXT NOT NULL,
    signature_b  TEXT NOT NULL,
    dx           REAL NOT NULL,
    dy           REAL NOT NULL,
    peak         REAL NOT NULL,
    PRIMARY KEY (folder_path, a, b)
);
"""

# Feature 006 (specs/006-reject-suggestions/data-model.md): quality measurements, answers to
# removal suggestions; plus the column photo_group.dup_check (added by ``_migrate_v4``).
_SCHEMA_V4 = """
CREATE TABLE IF NOT EXISTS item_quality (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    signature    TEXT NOT NULL,
    version      INTEGER NOT NULL,
    data         BLOB NOT NULL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS face_focus (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    signature    TEXT NOT NULL,
    boxes        TEXT NOT NULL,
    scores       TEXT NOT NULL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS suggestion_state (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    state        TEXT NOT NULL CHECK (state IN ('CONFIRMED','DISMISSED')),
    reasons      TEXT NOT NULL,
    signature    TEXT NOT NULL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);
"""

# Feature 007 (specs/007-object-recognition/data-model.md): subjects and objects per photo, and
# the focus measured on the main subject. Only new tables, so v4 → v5 is additive.
_SCHEMA_V5 = """
CREATE TABLE IF NOT EXISTS item_subjects (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    signature    TEXT NOT NULL,
    version      INTEGER NOT NULL,
    data         BLOB NOT NULL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS subject_focus (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    signature    TEXT NOT NULL,
    focus        REAL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);
"""

# Feature 010 (specs/010-image-descriptions/data-model.md Description): the image vector for text
# search and the generated sentence per photo. Only a new table, so v5 → v6 is additive.
_SCHEMA_V6 = """
CREATE TABLE IF NOT EXISTS item_description (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    signature    TEXT NOT NULL,
    model        TEXT NOT NULL,
    vector       BLOB NOT NULL,
    caption      TEXT NOT NULL,
    detail       TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

-- Feature 016: folders added to a session (absolute paths, in the order they were added; additive).
CREATE TABLE IF NOT EXISTS session_root (
    folder_path  TEXT NOT NULL,
    root         TEXT NOT NULL,
    position     INTEGER NOT NULL,
    PRIMARY KEY (folder_path, root)
);

-- Feature 015: content hashes for exact duplicates (additive: the schema version is unchanged, so
-- older LAICA versions keep opening the catalog normally and ignore this table).
CREATE TABLE IF NOT EXISTS item_content (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    signature    TEXT NOT NULL,
    kind         TEXT NOT NULL,
    hash         TEXT NOT NULL,
    PRIMARY KEY (folder_path, base_key, kind),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);

-- Feature 017: rotation and crop of a photo (additive; specs/017-crop-rotate-export/data-model.md).
CREATE TABLE IF NOT EXISTS item_edit (
    folder_path  TEXT NOT NULL,
    base_key     TEXT NOT NULL,
    turns        INTEGER NOT NULL DEFAULT 0,
    cx REAL, cy REAL, cw REAL, ch REAL,
    PRIMARY KEY (folder_path, base_key),
    FOREIGN KEY (folder_path, base_key) REFERENCES item(folder_path, base_key) ON DELETE CASCADE
);
"""

_SCHEMA = SCHEMA_V1 + _SCHEMA_V2 + _SCHEMA_V3 + _SCHEMA_V4 + _SCHEMA_V5 + _SCHEMA_V6


def _migrate_v7(conn: sqlite3.Connection) -> None:
    """item_description.detail (feature 010, data-model.md Description.detail): v6 rows get ""
    and are described again (their model id is older)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(item_description)")}
    if "detail" not in cols:
        conn.execute("ALTER TABLE item_description ADD COLUMN detail TEXT NOT NULL DEFAULT ''")


def _migrate_folder_sections(conn: sqlite3.Connection) -> None:
    """folder_session.folder_sections (feature 015), default on; additive, version unchanged."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(folder_session)")}
    if "folder_sections" not in cols:
        conn.execute("ALTER TABLE folder_session ADD COLUMN folder_sections INTEGER NOT NULL DEFAULT 1")


def _migrate_v4(conn: sqlite3.Connection) -> None:
    """photo_group.dup_check (feature 006, data-model.md Group duplicate switch), default off."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(photo_group)")}
    if "dup_check" not in cols:
        conn.execute("ALTER TABLE photo_group ADD COLUMN dup_check INTEGER NOT NULL DEFAULT 0")
_SET_SEP = "\x1f"


class StoreError(Exception):
    """Raised for unusable store files."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


class _EmptyCursor:
    def fetchone(self) -> None:
        return None

    def fetchall(self) -> list[sqlite3.Row]:
        return []

    def __iter__(self) -> Iterator[sqlite3.Row]:
        return iter(())


class _ReadOnlyConnection:
    """Runs SELECTs and silently drops writes (store opened read-only, never overwritten)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def execute(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Cursor | _EmptyCursor:
        if sql.lstrip().upper().startswith(("SELECT", "PRAGMA")):
            return self._conn.execute(sql, params)
        return _EmptyCursor()

    def executemany(self, sql: str, params: object) -> _EmptyCursor:
        return _EmptyCursor()


# Feature 013: settings about which folders were used; an anonymous dataset never takes them from
# the general catalog (data-model.md "Settings overlay").
FOLDER_SETTINGS = frozenset({"recent.folders", "export.last_target_parent"})


_KEYS: dict[str, str] = {}  # folder path as given → session key (SessionStore.key)


class SessionStore:
    """Thread-safe access to the sessions database (one connection, guarded by a lock).

    Feature 013: ``anonymous`` opens an anonymous dataset file (rollback journal, ``secure_delete``,
    ``dataset_meta``: one file at rest). ``settings_from`` is a store whose settings serve as
    starting values; it is only ever read, and never for the folder settings.
    """

    def __init__(self, db_path: Path, *, anonymous: bool = False,
                 settings_from: SessionStore | None = None) -> None:
        self.db_path = Path(db_path)
        self.anonymous = anonymous
        self.settings_from = settings_from
        self.read_only = False
        self._lock = threading.RLock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = self._connect()

    # -- connection ----------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        # Anonymous datasets are shared with worker processes writing thumbnails: wait for their
        # short write locks instead of failing (feature 013).
        conn = sqlite3.connect(self.db_path, check_same_thread=False, isolation_level=None,
                               timeout=30 if self.anonymous else 5)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            # Newer schema: never overwrite it; open read-only and let the UI warn.
            conn.close()
            uri = f"{self.db_path.resolve().as_uri()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False, isolation_level=None)
            self.read_only = True
        else:
            if self.anonymous:  # one file at rest, freed pages overwritten (research A3)
                conn.execute("PRAGMA journal_mode=DELETE")
                conn.execute("PRAGMA synchronous=FULL")
                conn.execute("PRAGMA secure_delete=ON")
                conn.execute(META_SCHEMA)
                conn.execute(THUMB_SCHEMA)
            else:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(_SCHEMA)
            _migrate_v4(conn)
            _migrate_v7(conn)
            _migrate_folder_sections(conn)
            if version < SCHEMA_VERSION:
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.row_factory = sqlite3.Row
        return conn

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        """One committed transaction; writes are dropped when read-only."""
        with self._lock:
            if self.read_only:
                yield _ReadOnlyConnection(self._conn)  # type: ignore[misc]
                return
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    @staticmethod
    def key(folder: Path | str) -> str:
        # Every write names its folder; resolving it touches the disk (slow on a USB drive), so the
        # key of a path is remembered for the run.
        text = str(folder)
        key = _KEYS.get(text)
        if key is None:
            key = normalise_folder_path(folder)
            if not os.path.isabs(text):
                return key  # relative: depends on the working folder
            if len(_KEYS) > 1024:
                _KEYS.clear()
            _KEYS[text] = key
        return key

    # -- open / reconcile ----------------------------------------------------------------

    def open(
        self, folder: Path, scanned: Sequence[Item] | None = None, *, prune_missing: bool = True,
        scope: Scope = Scope.TREE, roots: Sequence[str] = (),
    ) -> FolderSession:
        """Create or load the session for ``folder`` and reconcile it with a scan.

        Feature 016: ``roots`` are the ``root_key`` of the added folders that were scanned; photos
        of added folders that are not (removed from the session, or a drive not connected) are
        left untouched like out-of-scope photos.

        If ``scanned`` is not given, the folder is scanned here. ``prune_missing=False`` is used
        for rescans while the folder stays open, so items that went missing during this session
        stay visible (contracts/session-store.md, reconciliation). With ``scope`` TOP (feature
        012), stored photos in subfolders are left untouched: not loaded, not missing, not pruned.
        """
        if scanned is None:
            from laica.core.scanner import scan_folder

            scanned = scan_folder(folder, subfolders=scope is Scope.TREE)
        fkey = self.key(folder)
        folder = Path(folder).expanduser().resolve()
        with self._tx() as c:
            row = c.execute("SELECT * FROM folder_session WHERE folder_path=?", (fkey,)).fetchone()
            is_new = row is None
            now = _now()
            if is_new:
                c.execute(
                    "INSERT OR IGNORE INTO folder_session(folder_path, opened_at, updated_at) "
                    "VALUES (?,?,?)",
                    (fkey, now, now),
                )
            else:
                c.execute("UPDATE folder_session SET opened_at=? WHERE folder_path=?", (now, fkey))
            if prune_missing:
                # Prune items that were already missing at the previous open (in scope only).
                for r in c.execute("SELECT base_key FROM item WHERE folder_path=? AND missing=1", (fkey,)).fetchall():
                    if in_scope(r["base_key"], scope, roots):
                        c.execute("DELETE FROM item WHERE folder_path=? AND base_key=?", (fkey, r["base_key"]))
            stored_rows = {
                r["base_key"]: r
                for r in c.execute("SELECT * FROM item WHERE folder_path=?", (fkey,))
                if in_scope(r["base_key"], scope, roots)
            }
            stored_files: dict[str, list[sqlite3.Row]] = {}
            for r in c.execute("SELECT * FROM item_file WHERE folder_path=?", (fkey,)):
                stored_files.setdefault(r["base_key"], []).append(r)
            stored_shots = {
                r["base_key"]: r
                for r in c.execute("SELECT * FROM item_shot WHERE folder_path=?", (fkey,))
            }

            items: list[Item] = []
            for it in scanned:
                r = stored_rows.pop(it.base_key, None)
                if r is None:
                    c.execute(
                        "INSERT INTO item(folder_path, base_key) VALUES (?,?)", (fkey, it.base_key)
                    )
                else:
                    it.mark = validate_mark(r["mark"])
                    it.rating = validate_rating(r["rating"])
                    old = {(f["name"], f["size_bytes"], f["mtime_ns"]) for f in stored_files.get(it.base_key, [])}
                    new = {(f.name, f.size_bytes, f.mtime_ns) for f in it.files}
                    if old == new:
                        self._load_cached_metadata(it, r)
                        it.shot = self._cached_shot(stored_shots.get(it.base_key), it.signature)
                    else:
                        c.execute(
                            "UPDATE item SET capture_time=NULL, capture_time_is_fallback=0, "
                            "orientation=1, full_width=NULL, full_height=NULL, fingerprint=NULL, "
                            "fingerprint_is_fallback=0, fallback_size=NULL, missing=0 "
                            "WHERE folder_path=? AND base_key=?",
                            (fkey, it.base_key),
                        )
                    if r["missing"]:
                        c.execute(
                            "UPDATE item SET missing=0 WHERE folder_path=? AND base_key=?",
                            (fkey, it.base_key),
                        )
                self._write_files(c, fkey, it)
                items.append(it)

            # Items in the store but no longer on disk: kept for this session, flagged missing.
            for base_key, r in stored_rows.items():
                files = [
                    ImageFile(f["name"], FileRole(f["role"]), f["size_bytes"], f["mtime_ns"], f["sidecar_of"])
                    for f in stored_files.get(base_key, [])
                ]
                if not any(f.is_image for f in files):
                    c.execute("DELETE FROM item WHERE folder_path=? AND base_key=?", (fkey, base_key))
                    continue
                c.execute(
                    "UPDATE item SET missing=1 WHERE folder_path=? AND base_key=?", (fkey, base_key)
                )
                missing_item = Item(
                    base_key=base_key,
                    display_name=Path(files[0].name).stem,
                    files=files,
                    mark=validate_mark(r["mark"]),
                    rating=validate_rating(r["rating"]),
                    missing=True,
                )
                self._load_cached_metadata(missing_item, r)
                missing_item.shot = self._cached_shot(stored_shots.get(base_key), missing_item.signature)
                items.append(missing_item)

            srow = c.execute("SELECT * FROM folder_session WHERE folder_path=?", (fkey,)).fetchone()

        session = FolderSession(folder_path=folder, items=items, is_new=is_new)
        if srow is not None:
            session.sort_order = SortOrder(srow["sort_order"])
            with contextlib.suppress(IndexError, KeyError):  # read-only newer / older catalogs
                session.folder_sections = bool(srow["folder_sections"])
            session.last_selected_key = srow["last_selected_key"]
            session.restore_decision = RestoreDecision(srow["restore_decision"])
            session.restored_from = srow["restored_from"]
            session.opened_at = _parse_dt(srow["opened_at"])
            session.updated_at = _parse_dt(srow["updated_at"])
        try:
            edits = self.load_edits(folder)  # feature 017
        except sqlite3.Error:
            edits = {}  # a read-only catalog of an older version has no edits table
        for it in items:
            it.edit = edits.get(it.base_key, it.edit)
        return session

    @staticmethod
    def _cached_shot(r: sqlite3.Row | None, signature: str) -> ShotInfo | None:
        """A stored ShotInfo if it was read from these files by the current reader."""
        from laica.core import makernotes

        if r is None or r["signature"] != signature or r["reader_version"] != makernotes.READER_VERSION:
            return None
        try:
            return ShotInfo.from_dict(json.loads(r["data"]))
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _load_cached_metadata(it: Item, r: sqlite3.Row) -> None:
        it.capture_time = _parse_dt(r["capture_time"])
        it.capture_time_is_fallback = bool(r["capture_time_is_fallback"])
        it.orientation = r["orientation"] or 1
        it.full_width = r["full_width"]
        it.full_height = r["full_height"]
        it.fingerprint = r["fingerprint"]
        it.fingerprint_is_fallback = bool(r["fingerprint_is_fallback"])

    @staticmethod
    def _write_files(c: sqlite3.Connection, fkey: str, it: Item) -> None:
        c.execute("DELETE FROM item_file WHERE folder_path=? AND base_key=?", (fkey, it.base_key))
        c.executemany(
            "INSERT OR REPLACE INTO item_file(folder_path, base_key, name, role, sidecar_of, "
            "size_bytes, mtime_ns) VALUES (?,?,?,?,?,?,?)",
            [
                (fkey, it.base_key, f.name, f.role.value, f.sidecar_of, f.size_bytes, f.mtime_ns)
                for f in it.files
            ],
        )

    def _touch(self, c: sqlite3.Connection, fkey: str) -> None:
        c.execute("UPDATE folder_session SET updated_at=? WHERE folder_path=?", (_now(), fkey))

    # -- metadata cache ------------------------------------------------------------------

    def save_metadata(
        self, folder: Path, key: str, meta: ItemMetadata, fp: Fingerprint | None = None,
        fallback_size: int | None = None,
    ) -> None:
        """Cache the metadata (and optionally the fingerprint) of one item."""
        self.save_metadata_many(folder, [(key, meta, fp, fallback_size)])

    def save_metadata_many(
        self, folder: Path,
        rows: Sequence[tuple[str, ItemMetadata, Fingerprint | None, int | None]],
    ) -> None:
        """Cache metadata for many items in one transaction."""
        if not rows:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            for key, meta, fp, fallback_size in rows:
                capture = meta.capture_time.isoformat() if meta.capture_time else None
                c.execute(
                    "UPDATE item SET capture_time=?, capture_time_is_fallback=?, orientation=?, "
                    "full_width=?, full_height=?, "
                    "fingerprint=COALESCE(?, fingerprint), "
                    "fingerprint_is_fallback=CASE WHEN ? IS NULL THEN fingerprint_is_fallback ELSE ? END, "
                    "fallback_size=COALESCE(?, fallback_size) "
                    "WHERE folder_path=? AND base_key=?",
                    (
                        capture, int(meta.is_fallback), meta.orientation, meta.full_width,
                        meta.full_height,
                        fp.value if fp else None,
                        fp.value if fp else None, int(fp.is_fallback) if fp else 0,
                        fallback_size, fkey, key,
                    ),
                )
                if meta.shot is not None:
                    c.execute(
                        "INSERT OR REPLACE INTO item_shot(folder_path, base_key, signature, "
                        "reader_version, data) SELECT ?,?,?,?,? WHERE EXISTS "
                        "(SELECT 1 FROM item WHERE folder_path=? AND base_key=?)",
                        (fkey, key, meta.shot.signature, meta.shot.reader_version,
                         json.dumps(meta.shot.to_dict()), fkey, key),
                    )

    # -- decisions -----------------------------------------------------------------------

    def write_decisions(
        self, folder: Path, marks: Mapping[str, Mark] | None = None,
        ratings: Mapping[str, int] | None = None,
    ) -> None:
        """Write per-item marks and/or ratings in one committed transaction."""
        fkey = self.key(folder)
        mark_rows = [(validate_mark(m).value, fkey, k) for k, m in (marks or {}).items()]
        rating_rows = [(validate_rating(r), fkey, k) for k, r in (ratings or {}).items()]
        with self._tx() as c:
            if mark_rows:
                c.executemany("UPDATE item SET mark=? WHERE folder_path=? AND base_key=?", mark_rows)
            if rating_rows:
                c.executemany("UPDATE item SET rating=? WHERE folder_path=? AND base_key=?", rating_rows)
            self._touch(c, fkey)

    def set_mark(self, folder: Path, keys: Sequence[str], mark: Mark) -> None:
        mark = validate_mark(mark)
        self.write_decisions(folder, marks={k: mark for k in keys})

    def set_rating(self, folder: Path, keys: Sequence[str], rating: int) -> None:
        rating = validate_rating(rating)
        self.write_decisions(folder, ratings={k: rating for k in keys})

    # -- moved-folder restore (research R16) ----------------------------------------------

    def set_restore_decision(
        self, folder: Path, decision: RestoreDecision, restored_from: str | None = None
    ) -> None:
        fkey = self.key(folder)
        with self._tx() as c:
            c.execute(
                "UPDATE folder_session SET restore_decision=?, restored_from=? WHERE folder_path=?",
                (RestoreDecision(decision).value, restored_from, fkey),
            )

    def _stored_items(self, fkey: str) -> list[StoredItem]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT base_key, fingerprint, fingerprint_is_fallback, fallback_size, capture_time, "
                "mark, rating FROM item WHERE folder_path=? AND fingerprint IS NOT NULL",
                (fkey,),
            ).fetchall()
        return [
            StoredItem(
                base_key=r["base_key"], fingerprint=r["fingerprint"],
                fingerprint_is_fallback=bool(r["fingerprint_is_fallback"]),
                fallback_size=r["fallback_size"], capture_time=_parse_dt(r["capture_time"]),
                mark=Mark(r["mark"]), rating=r["rating"],
            )
            for r in rows
        ]

    def find_session_match(self, folder: Path, items: Sequence[Item]) -> SessionMatch | None:
        """Best earlier session whose photos match ≥ 90 % of this folder's items (FR-017b)."""
        from laica.core.fingerprint import match_items

        fkey = self.key(folder)
        with self._lock:
            row = self._conn.execute(
                "SELECT restore_decision FROM folder_session WHERE folder_path=?", (fkey,)
            ).fetchone()
        if row is not None and row["restore_decision"] != RestoreDecision.NONE.value:
            return None
        present = [it for it in items if not it.missing]
        fps = sorted({it.fingerprint for it in present if it.fingerprint})
        if not present or not fps:
            return None
        needed = RESTORE_MATCH_THRESHOLD * len(present)
        hits: dict[str, int] = {}
        with self._lock:
            for i in range(0, len(fps), 900):
                chunk = fps[i : i + 900]
                marks = ",".join("?" * len(chunk))
                for r in self._conn.execute(
                    f"SELECT folder_path, COUNT(*) AS hits FROM item WHERE fingerprint IN ({marks}) "  # noqa: S608
                    "AND folder_path <> ? GROUP BY folder_path",
                    (*chunk, fkey),
                ):
                    hits[r["folder_path"]] = hits.get(r["folder_path"], 0) + r["hits"]
            updated = {
                r["folder_path"]: _parse_dt(r["updated_at"])
                for r in self._conn.execute("SELECT folder_path, updated_at FROM folder_session")
            }
        best: SessionMatch | None = None
        for source, count in sorted(hits.items(), key=lambda kv: -kv[1]):
            if count < needed:
                continue
            stored = self._stored_items(source)
            matched = match_items(present, stored)
            ratio = len(matched) / len(present)
            if ratio < RESTORE_MATCH_THRESHOLD:
                continue
            decided = {s.base_key for s in stored if s.mark is not Mark.NONE or s.rating > 0}
            if not decided.intersection(matched.values()):
                continue  # nothing to restore from this session
            cand = SessionMatch(source, updated.get(source), matched, ratio)
            if best is None or (len(cand.matched), cand.source_updated_at or datetime.min.replace(tzinfo=UTC)) > (
                len(best.matched), best.source_updated_at or datetime.min.replace(tzinfo=UTC)
            ):
                best = cand
        return best

    def apply_restore(self, folder: Path, match: SessionMatch) -> DecisionChange:
        """Copy marks/ratings of matched items that are still untouched here (FR-017c)."""
        fkey = self.key(folder)
        source = {s.base_key: s for s in self._stored_items(match.source_folder)}
        before: dict[str, tuple[Mark, int]] = {}
        after: dict[str, tuple[Mark, int]] = {}
        with self._tx() as c:
            current = {
                r["base_key"]: (Mark(r["mark"]), r["rating"])
                for r in c.execute("SELECT base_key, mark, rating FROM item WHERE folder_path=?", (fkey,))
            }
            for new_key, old_key in match.matched.items():
                src = source.get(old_key)
                cur = current.get(new_key)
                if src is None or cur is None or cur != (Mark.NONE, 0):
                    continue
                if src.mark is Mark.NONE and src.rating == 0:
                    continue
                before[new_key] = cur
                after[new_key] = (src.mark, src.rating)
                c.execute(
                    "UPDATE item SET mark=?, rating=? WHERE folder_path=? AND base_key=?",
                    (src.mark.value, src.rating, fkey, new_key),
                )
            c.execute(
                "UPDATE folder_session SET restore_decision=?, restored_from=? WHERE folder_path=?",
                (RestoreDecision.RESTORED.value, match.source_folder, fkey),
            )
            self._touch(c, fkey)
        return DecisionChange(
            item_keys=tuple(after), kind=DecisionKind.RESTORE, before=before, after=after
        )

    # -- finalize ------------------------------------------------------------------------

    def apply_finalize_result(self, folder: Path, result: RemovalResult, plan: RemovalPlan) -> None:
        """Bring the store in line with what finalize removed (one transaction).

        * An item with no image file left is removed from the session.
        * An item with image files left keeps its rating. A partial entry (the user kept an
          image file) becomes unmarked; an entry with failed files stays rejected for a retry.
        """
        fkey = self.key(folder)
        removed = result.removed_names()
        with self._tx() as c:
            for entry in plan.entries:
                all_files = [*entry.remove, *entry.keep]
                for f in all_files:
                    if f.name in removed:
                        c.execute(
                            "DELETE FROM item_file WHERE folder_path=? AND name=?", (fkey, f.name)
                        )
                left = [f for f in all_files if f.is_image and f.name not in removed]
                if not left:
                    c.execute(
                        "DELETE FROM item WHERE folder_path=? AND base_key=?", (fkey, entry.item_key)
                    )
                elif entry.partial:
                    c.execute(
                        "UPDATE item SET mark=? WHERE folder_path=? AND base_key=?",
                        (Mark.NONE.value, fkey, entry.item_key),
                    )
            self._touch(c, fkey)

    # -- groups (feature 003, data-model.md Group) ---------------------------------------

    def load_groups(self, folder: Path) -> list[Group]:
        """The stored groups of ``folder``; groups left without members are dropped."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM photo_group WHERE folder_path=? ORDER BY created_at, id", (fkey,)
            ).fetchall()
            members: dict[str, list[str]] = {}
            for r in self._conn.execute(
                "SELECT group_id, base_key FROM group_member WHERE folder_path=? "
                "ORDER BY group_id, position", (fkey,)
            ):
                members.setdefault(r["group_id"], []).append(r["base_key"])
        groups = []
        for r in rows:
            keys = members.get(r["id"])
            if not keys:
                continue
            day = date.fromisoformat(r["day"]) if r["day"] else None
            groups.append(Group(r["id"], fkey, r["name"], GroupOrigin(r["origin"]), tuple(keys), day))
        return groups

    def save_groups(
        self, folder: Path, groups: Sequence[Group], removed_ids: Sequence[str] = (),
        *, replace_all: bool = False, only_if: Callable[[], bool] | None = None,
    ) -> bool:
        """Write groups and their members in one transaction; only changed members are written.

        ``removed_ids`` are deleted first; ``replace_all`` deletes every other group of the
        folder (a fresh suggestion or regroup). Members whose item is not in the catalog are
        skipped. ``only_if`` is checked inside the transaction (a background save of a
        suggestion is dropped if the user edited the grouping meanwhile); returns whether it wrote.
        """
        fkey = self.key(folder)
        now = _now()
        with self._tx() as c:
            if only_if is not None and not only_if():
                return False
            if replace_all:
                c.execute("DELETE FROM photo_group WHERE folder_path=?", (fkey,))
            elif removed_ids:
                c.executemany("DELETE FROM photo_group WHERE id=? AND folder_path=?",
                              [(gid, fkey) for gid in removed_ids])
            if not groups:
                return True
            known = {r["base_key"] for r in c.execute(
                "SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            for g in groups:
                c.execute(
                    "INSERT INTO photo_group(id, folder_path, name, origin, day, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, "
                    "origin=excluded.origin, day=excluded.day, updated_at=excluded.updated_at",
                    (g.id, fkey, g.name, g.origin.value, g.day.isoformat() if g.day else None, now, now),
                )
                # The gallery orders members by capture time, so only membership matters here.
                stored = {r["base_key"] for r in c.execute(
                    "SELECT base_key FROM group_member WHERE group_id=?", (g.id,))}
                wanted = {k for k in g.members if k in known}
                gone = stored - wanted
                if gone:
                    c.executemany("DELETE FROM group_member WHERE group_id=? AND base_key=?",
                                  [(g.id, k) for k in gone])
                c.executemany(
                    "INSERT OR REPLACE INTO group_member(folder_path, base_key, group_id, position) "
                    "VALUES (?,?,?,?)",
                    [(fkey, k, g.id, i) for i, k in enumerate(g.members) if k in wanted - stored],
                )
            # Groups that lost all their members to the groups written above.
            c.execute(
                "DELETE FROM photo_group WHERE folder_path=? AND id NOT IN "
                "(SELECT DISTINCT group_id FROM group_member WHERE folder_path=?)", (fkey, fkey),
            )
        return True

    # -- stacks (feature 004, data-model.md Stack) -----------------------------------------

    def load_stacks(self, folder: Path) -> list[Stack]:
        """The stored stacks of ``folder``; stacks left with fewer than two members are dropped
        and a cover that is no longer a member falls back to the first member."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM stack WHERE folder_path=? ORDER BY created_at, id", (fkey,)
            ).fetchall()
            members: dict[str, list[str]] = {}
            for r in self._conn.execute(
                "SELECT stack_id, base_key FROM stack_member WHERE folder_path=? "
                "ORDER BY stack_id, position", (fkey,)
            ):
                members.setdefault(r["stack_id"], []).append(r["base_key"])
        stacks = []
        for r in rows:
            keys = members.get(r["id"], [])
            if len(keys) < 2:
                continue
            try:
                kind, origin = StackKind(r["kind"]), StackOrigin(r["origin"])
            except ValueError:
                continue
            cover = r["cover"] if r["cover"] in keys else keys[0]
            stacks.append(Stack(r["id"], fkey, kind, tuple(keys), cover, origin))
        return stacks

    def save_stacks(
        self, folder: Path, stacks: Sequence[Stack], removed_ids: Sequence[str] = (),
        *, replace_all: bool = False,
    ) -> None:
        """Write stacks and their members (in shooting order) in one transaction.

        ``removed_ids`` are deleted first; ``replace_all`` deletes every other stack of the folder.
        Members whose item is not in the catalog are skipped.
        """
        fkey = self.key(folder)
        now = _now()
        with self._tx() as c:
            if replace_all:
                c.execute("DELETE FROM stack WHERE folder_path=?", (fkey,))
            elif removed_ids:
                c.executemany("DELETE FROM stack WHERE id=? AND folder_path=?",
                              [(sid, fkey) for sid in removed_ids])
            if not stacks:
                return
            known = {r["base_key"] for r in c.execute(
                "SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            for st in stacks:
                c.execute(
                    "INSERT INTO stack(id, folder_path, kind, origin, cover, created_at) "
                    "VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, "
                    "origin=excluded.origin, cover=excluded.cover",
                    (st.id, fkey, st.kind.value, st.origin.value, st.cover, now),
                )
                c.execute("DELETE FROM stack_member WHERE stack_id=?", (st.id,))
                c.executemany(
                    "INSERT OR REPLACE INTO stack_member(folder_path, base_key, stack_id, position) "
                    "VALUES (?,?,?,?)",
                    [(fkey, k, st.id, i) for i, k in enumerate(st.members) if k in known],
                )
            c.execute(
                "DELETE FROM stack WHERE folder_path=? AND id NOT IN "
                "(SELECT DISTINCT stack_id FROM stack_member WHERE folder_path=?)", (fkey, fkey),
            )

    def dismiss_stacks(self, folder: Path, member_sets: Sequence[Sequence[str]]) -> None:
        """Remember dissolved suggestions so they are not suggested again (FR-017)."""
        fkey = self.key(folder)
        with self._tx() as c:
            c.executemany(
                "INSERT OR IGNORE INTO stack_dismissed(folder_path, members) VALUES (?,?)",
                [(fkey, _SET_SEP.join(sorted(set(ms)))) for ms in member_sets if ms],
            )

    def undismiss_stacks(self, folder: Path, member_sets: Sequence[Sequence[str]]) -> None:
        fkey = self.key(folder)
        with self._tx() as c:
            c.executemany(
                "DELETE FROM stack_dismissed WHERE folder_path=? AND members=?",
                [(fkey, _SET_SEP.join(sorted(set(ms)))) for ms in member_sets if ms],
            )

    def dismissed_sets(self, folder: Path) -> set[frozenset[str]]:
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT members FROM stack_dismissed WHERE folder_path=?", (fkey,)
            ).fetchall()
        return {frozenset(r["members"].split(_SET_SEP)) for r in rows}

    def save_pano_pairs(self, folder: Path, pairs: Sequence[PanoPair]) -> None:
        if not pairs:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            c.executemany(
                "INSERT OR REPLACE INTO pano_pair(folder_path, a, b, signature_a, signature_b, dx, dy, "
                "peak) VALUES (?,?,?,?,?,?,?,?)",
                [(fkey, p.a, p.b, p.signature_a, p.signature_b, p.dx, p.dy, p.peak) for p in pairs],
            )

    def load_pano_pairs(self, folder: Path) -> dict[tuple[str, str], PanoPair]:
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute("SELECT * FROM pano_pair WHERE folder_path=?", (fkey,)).fetchall()
        return {(r["a"], r["b"]): PanoPair(r["a"], r["b"], r["signature_a"], r["signature_b"],
                                           r["dx"], r["dy"], r["peak"]) for r in rows}

    # -- descriptors (feature 003, data-model.md Descriptor) -------------------------------

    def load_descriptors(self, folder: Path) -> dict[str, tuple[str, Descriptor]]:
        """``item key → (signature, descriptor)``; rows of other versions are left out."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM item_descriptor WHERE folder_path=?", (fkey,)
            ).fetchall()
        result = {}
        for r in rows:
            try:
                d = Descriptor(Descriptor.unsigned(r["phash"]), bytes(r["grid"]), bytes(r["hist"]),
                               r["version"])
            except ValueError:
                continue
            result[r["base_key"]] = (r["signature"], d)
        return result

    def save_descriptors(self, folder: Path, rows: Sequence[tuple[str, str, Descriptor]]) -> None:
        """Store ``(item key, signature, descriptor)`` rows in one transaction."""
        if not rows:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            known = {r["base_key"] for r in c.execute(
                "SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            c.executemany(
                "INSERT OR REPLACE INTO item_descriptor(folder_path, base_key, signature, version, "
                "phash, grid, hist) VALUES (?,?,?,?,?,?,?)",
                [(fkey, k, sig, d.version, d.phash_signed, d.grid, d.hist)
                 for k, sig, d in rows if k in known],
            )

    # -- suggested rejects (feature 006, data-model.md) -----------------------------------------

    def load_qualities(self, folder: Path) -> dict[str, tuple[str, int, bytes]]:
        """``item key → (signature, version, packed measurement)`` (data-model.md QualityMeasure)."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT base_key, signature, version, data FROM item_quality WHERE folder_path=?", (fkey,)
            ).fetchall()
        return {r["base_key"]: (r["signature"], r["version"], bytes(r["data"])) for r in rows}

    def save_qualities(self, folder: Path, rows: Sequence[tuple[str, str, int, bytes]]) -> None:
        """Store ``(item key, signature, version, data)`` rows in one transaction."""
        if not rows:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            known = {r["base_key"] for r in c.execute(
                "SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            c.executemany(
                "INSERT OR REPLACE INTO item_quality(folder_path, base_key, signature, version, data) "
                "VALUES (?,?,?,?,?)",
                [(fkey, k, sig, v, data) for k, sig, v, data in rows if k in known],
            )

    def load_face_focus(self, folder: Path) -> dict[str, tuple[str, str, str]]:
        """``item key → (signature, boxes JSON, scores JSON)``: focus measured on the faces."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT base_key, signature, boxes, scores FROM face_focus WHERE folder_path=?", (fkey,)).fetchall()
        return {r["base_key"]: (r["signature"], r["boxes"], r["scores"]) for r in rows}

    def save_face_focus(self, folder: Path, rows: Sequence[tuple[str, str, str, str]]) -> None:
        if not rows:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            known = {r["base_key"] for r in c.execute("SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            c.executemany("INSERT OR REPLACE INTO face_focus(folder_path, base_key, signature, boxes, scores) "
                          "VALUES (?,?,?,?,?)", [(fkey, *r) for r in rows if r[0] in known])

    # -- subjects and objects (feature 007, data-model.md) -----------------------------------------

    def load_subjects(self, folder: Path) -> dict[str, tuple[str, int, bytes]]:
        """``item key → (signature, version, packed SubjectInfo)``."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT base_key, signature, version, data FROM item_subjects WHERE folder_path=?", (fkey,)
            ).fetchall()
        return {r["base_key"]: (r["signature"], r["version"], bytes(r["data"])) for r in rows}

    def save_subjects(self, folder: Path, rows: Sequence[tuple[str, str, int, bytes]]) -> None:
        """Store ``(item key, signature, version, data)`` rows in one transaction."""
        if not rows:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            known = {r["base_key"] for r in c.execute("SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            c.executemany(
                "INSERT OR REPLACE INTO item_subjects(folder_path, base_key, signature, version, data) "
                "VALUES (?,?,?,?,?)", [(fkey, k, sig, v, data) for k, sig, v, data in rows if k in known])

    # -- descriptions (feature 010, data-model.md Description) ----------------------------------------

    def load_descriptions(self, folder: Path) -> dict[str, tuple[str, str, bytes, str, str]]:
        """``item key → (signature, model, packed vector, caption, detail)``."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT base_key, signature, model, vector, caption, detail FROM item_description "
                "WHERE folder_path=?",
                (fkey,)).fetchall()
        return {r["base_key"]: (r["signature"], r["model"], bytes(r["vector"]), r["caption"], r["detail"])
                for r in rows}

    def save_descriptions(self, folder: Path, rows: Sequence[tuple[str, str, str, bytes, str, str]]) -> None:
        """Store ``(item key, signature, model, packed vector, caption, detail)`` rows in one
        transaction."""
        if not rows:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            known = {r["base_key"] for r in c.execute("SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            c.executemany(
                "INSERT OR REPLACE INTO item_description(folder_path, base_key, signature, model, vector, caption, "
                "detail) VALUES (?,?,?,?,?,?,?)", [(fkey, *r) for r in rows if r[0] in known])

    def load_subject_focus(self, folder: Path) -> dict[str, tuple[str, float]]:
        """``item key → (signature, focus)``; NaN focus: too few edges to judge."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT base_key, signature, focus FROM subject_focus WHERE folder_path=?", (fkey,)).fetchall()
        return {r["base_key"]: (r["signature"], float("nan") if r["focus"] is None else float(r["focus"]))
                for r in rows}

    def save_subject_focus(self, folder: Path, rows: Sequence[tuple[str, str, float]]) -> None:
        if not rows:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            known = {r["base_key"] for r in c.execute("SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            c.executemany("INSERT OR REPLACE INTO subject_focus(folder_path, base_key, signature, focus) "
                          "VALUES (?,?,?,?)",
                          [(fkey, k, sig, None if f != f else f) for k, sig, f in rows if k in known])

    def suggestion_states(self, folder: Path) -> dict[str, SuggestionState]:
        """The user's answers to removal suggestions (data-model.md SuggestionState)."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT base_key, state, reasons, signature FROM suggestion_state WHERE folder_path=?", (fkey,)
            ).fetchall()
        return {r["base_key"]: SuggestionState(SuggestionStatus(r["state"]),
                                               tuple(x for x in r["reasons"].split(",") if x), r["signature"])
                for r in rows}

    def save_suggestion_states(self, folder: Path, states: Mapping[str, SuggestionState | None]) -> None:
        """Write answers; ``None`` removes an item's answer (an open suggestion again)."""
        if not states:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            known = {r["base_key"] for r in c.execute(
                "SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            gone = [(fkey, k) for k, st in states.items() if st is None]
            if gone:
                c.executemany("DELETE FROM suggestion_state WHERE folder_path=? AND base_key=?", gone)
            c.executemany(
                "INSERT OR REPLACE INTO suggestion_state(folder_path, base_key, state, reasons, signature) "
                "VALUES (?,?,?,?,?)",
                [(fkey, k, st.state.value, ",".join(st.reasons), st.signature)
                 for k, st in states.items() if st is not None and k in known],
            )

    def dup_check_groups(self, folder: Path) -> set[str]:
        """Ids of the groups with "weaker near-duplicates" switched on (data-model.md)."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM photo_group WHERE folder_path=? AND dup_check=1", (fkey,)).fetchall()
        return {r["id"] for r in rows}

    def set_dup_check(self, folder: Path, group_ids: Sequence[str], on: bool) -> None:
        fkey = self.key(folder)
        with self._tx() as c:
            c.executemany("UPDATE photo_group SET dup_check=? WHERE id=? AND folder_path=?",
                          [(1 if on else 0, gid, fkey) for gid in group_ids])

    # -- export log (feature 003, data-model.md ExportLog) --------------------------------

    @staticmethod
    def _export_log_rows(
        fkey: str, rows: Sequence[tuple[str, str, str, Mark, int]]
    ) -> list[tuple[object, ...]]:
        now = _now()
        return [(fkey, key, target, group, Mark(mark).value, rating, now)
                for key, target, group, mark, rating in rows]

    def append_export_log(self, folder: Path, rows: Sequence[tuple[str, str, str, Mark, int]]) -> None:
        """``(item key, target path, group name, mark, rating)`` per moved photo."""
        fkey = self.key(folder)
        with self._tx() as c:
            c.executemany(
                "INSERT INTO export_log(folder_path, base_key, target_path, group_name, mark, rating, "
                "exported_at) VALUES (?,?,?,?,?,?,?)", self._export_log_rows(fkey, rows),
            )

    def export_log(self, folder: Path) -> list[tuple[str, str, str, Mark, int]]:
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM export_log WHERE folder_path=? ORDER BY rowid", (fkey,)
            ).fetchall()
        return [(r["base_key"], r["target_path"], r["group_name"], Mark(r["mark"]), r["rating"])
                for r in rows]

    def apply_export_result(self, folder: Path, result: ExportResult, plan: ExportPlan) -> None:
        """Moved photos leave the session; one ``export_log`` row each (data-model.md ExportLog).

        One transaction. Their groups lose them (``group_member`` rows cascade with the item).
        """
        from laica.core.export import PhotoStatus

        fkey = self.key(folder)
        entries = {e.item_key: (f, e) for f, e in plan.entries}
        rows = []
        for photo in result.photos:
            if photo.status is not PhotoStatus.MOVED or photo.item_key not in entries:
                continue
            _folder, entry = entries[photo.item_key]
            target = str(photo.targets[0]) if photo.targets else str(plan.target / photo.folder)
            rows.append((photo.item_key, target, entry.group_name, entry.mark, entry.rating))
        if not rows:
            return
        with self._tx() as c:
            c.executemany("DELETE FROM item WHERE folder_path=? AND base_key=?",
                          [(fkey, key) for key, *_rest in rows])
            c.executemany(
                "INSERT INTO export_log(folder_path, base_key, target_path, group_name, mark, rating, "
                "exported_at) VALUES (?,?,?,?,?,?,?)", self._export_log_rows(fkey, rows),
            )
            c.execute(
                "DELETE FROM photo_group WHERE folder_path=? AND id NOT IN "
                "(SELECT DISTINCT group_id FROM group_member WHERE folder_path=?)", (fkey, fkey),
            )
            self._touch(c, fkey)

    # -- view state ----------------------------------------------------------------------

    def save_view_state(
        self, folder: Path, last_selected_key: str | None, sort_order: SortOrder
    ) -> None:
        fkey = self.key(folder)
        with self._tx() as c:
            c.execute(
                "UPDATE folder_session SET last_selected_key=?, sort_order=? WHERE folder_path=?",
                (last_selected_key, SortOrder(sort_order).value, fkey),
            )

    def set_folder_sections(self, folder: Path, on: bool) -> None:
        """Feature 015: separate the subfolders of ``folder`` (on) or treat them as one folder."""
        with self._tx() as c:
            c.execute("UPDATE folder_session SET folder_sections=? WHERE folder_path=?",
                      (1 if on else 0, self.key(folder)))

    # -- added folders (feature 016) -------------------------------------------------------------

    def load_roots(self, folder: Path) -> list[Path]:
        """The folders added to ``folder``'s session, in the order they were added."""
        with self._lock:
            rows = self._conn.execute("SELECT root FROM session_root WHERE folder_path=? ORDER BY position",
                                      (self.key(folder),)).fetchall()
        return [Path(r["root"]) for r in rows]

    def add_root(self, folder: Path, root: Path) -> None:
        fkey = self.key(folder)
        with self._tx() as c:
            pos = c.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM session_root WHERE folder_path=?",
                            (fkey,)).fetchone()[0]
            c.execute("INSERT OR IGNORE INTO session_root(folder_path, root, position) VALUES (?,?,?)",
                      (fkey, str(Path(root).expanduser().resolve()), pos))

    def remove_root(self, folder: Path, root: Path) -> None:
        """Take a folder out of the session; its photos' data stays (untouched) for a later re-add."""
        with self._tx() as c:
            c.execute("DELETE FROM session_root WHERE folder_path=? AND root=?",
                      (self.key(folder), str(Path(root).expanduser().resolve())))

    # -- content hashes (feature 015) --------------------------------------------------------

    def load_content_hashes(self, folder: Path) -> dict[tuple[str, str], tuple[str, str]]:
        """``(item key, kind) → (signature, hash)``."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute("SELECT * FROM item_content WHERE folder_path=?", (fkey,)).fetchall()
        return {(r["base_key"], r["kind"]): (r["signature"], r["hash"]) for r in rows}

    def save_content_hashes(self, folder: Path, rows: Sequence[tuple[str, str, str, str]]) -> None:
        """Store ``(item key, signature, kind, hash)`` rows in one transaction."""
        if not rows:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            known = {r["base_key"] for r in c.execute("SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            c.executemany("INSERT OR REPLACE INTO item_content(folder_path, base_key, signature, kind, hash) "
                          "VALUES (?,?,?,?,?)", [(fkey, k, sig, kind, h) for k, sig, kind, h in rows if k in known])

    # -- edits (feature 017) ----------------------------------------------------------------

    def load_edits(self, folder: Path) -> dict[str, PhotoEdit]:
        """``item key -> PhotoEdit`` of the photos that have one."""
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute("SELECT * FROM item_edit WHERE folder_path=?", (fkey,)).fetchall()
        out: dict[str, PhotoEdit] = {}
        for r in rows:
            crop = None
            if r["cw"] is not None and r["ch"] is not None:
                try:
                    crop = CropRect(r["cx"], r["cy"], r["cw"], r["ch"])
                except ValueError:
                    crop = None
            edit = PhotoEdit(r["turns"], crop)
            if not edit.is_none:
                out[r["base_key"]] = edit
        return out

    def save_edits(self, folder: Path, edits: Mapping[str, PhotoEdit]) -> None:
        """Store the edits (a photo without an edit loses its row) in one transaction."""
        if not edits:
            return
        fkey = self.key(folder)
        with self._tx() as c:
            known = {r["base_key"] for r in c.execute("SELECT base_key FROM item WHERE folder_path=?", (fkey,))}
            gone = [(fkey, k) for k, e in edits.items() if e.is_none]
            rows = [(fkey, k, e.turns, *((e.crop.x, e.crop.y, e.crop.w, e.crop.h) if e.crop else (None,) * 4))
                    for k, e in edits.items() if not e.is_none and k in known]
            if gone:
                c.executemany("DELETE FROM item_edit WHERE folder_path=? AND base_key=?", gone)
            if rows:
                c.executemany("INSERT OR REPLACE INTO item_edit(folder_path, base_key, turns, cx, cy, cw, ch) "
                              "VALUES (?,?,?,?,?,?,?)", rows)

    # -- starting over ---------------------------------------------------------------------

    def forget_folder(self, folder: Path) -> None:
        """Remove everything LAICA knows about ``folder``: its session, marks, ratings, groups,
        descriptors and export log (cascades). The photo files are not touched."""
        fkey = self.key(folder)
        with self._tx() as c:
            c.execute("DELETE FROM folder_session WHERE folder_path=?", (fkey,))

    def reset_settings(self, keep: Sequence[str] = ("recent.folders",)) -> None:
        """All preferences (and custom shortcuts) back to their defaults, except ``keep``."""
        with self._tx() as c:
            marks = ",".join("?" * len(keep))
            c.execute(f"DELETE FROM preference WHERE key NOT IN ({marks})", tuple(keep))  # noqa: S608

    # -- settings ------------------------------------------------------------------------

    def get_setting(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM preference WHERE key=?", (key,)).fetchone()
        if row is not None:
            return str(row["value"])
        if self.settings_from is not None and key not in FOLDER_SETTINGS:
            return self.settings_from.get_setting(key)  # read only (feature 013)
        return SETTING_DEFAULTS.get(key)

    def set_setting(self, key: str, value: str) -> None:
        with self._tx() as c:
            c.execute(
                "INSERT INTO preference(key, value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def get_bool(self, key: str) -> bool:
        return (self.get_setting(key) or "").lower() in {"1", "true", "yes", "on"}

    def get_int(self, key: str) -> int:
        value = self.get_setting(key)
        try:
            return int(value) if value is not None else int(SETTING_DEFAULTS[key])
        except ValueError:
            return int(SETTING_DEFAULTS[key])

    # -- reading helpers (tests and diagnostics) -----------------------------------------

    def stored_marks(self, folder: Path) -> dict[str, tuple[Mark, int]]:
        fkey = self.key(folder)
        with self._lock:
            rows = self._conn.execute(
                "SELECT base_key, mark, rating FROM item WHERE folder_path=?", (fkey,)
            ).fetchall()
        return {r["base_key"]: (Mark(r["mark"]), r["rating"]) for r in rows}
