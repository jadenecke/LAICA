"""SQLite session store (contracts/session-store.md, research R8).

The application's own catalog of culling state, in the per-user data directory. Nothing is ever
written to the user's photo folders. Every mutating call is committed before it returns.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from laica.core.models import (
    RESTORE_MATCH_THRESHOLD,
    SETTING_DEFAULTS,
    DecisionChange,
    DecisionKind,
    FileRole,
    Fingerprint,
    FolderSession,
    ImageFile,
    Item,
    ItemMetadata,
    Mark,
    RemovalPlan,
    RemovalResult,
    RestoreDecision,
    SessionMatch,
    SortOrder,
    StoredItem,
    validate_mark,
    validate_rating,
)
from laica.platform.paths import normalise_folder_path

SCHEMA_VERSION = 1

_SCHEMA = """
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


class SessionStore:
    """Thread-safe access to the sessions database (one connection, guarded by a lock)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.read_only = False
        self._lock = threading.RLock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = self._connect()

    # -- connection ----------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False, isolation_level=None)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            # Newer schema: never overwrite it; open read-only and let the UI warn.
            conn.close()
            uri = f"{self.db_path.resolve().as_uri()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False, isolation_level=None)
            self.read_only = True
        else:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(_SCHEMA)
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
        return normalise_folder_path(folder)

    # -- open / reconcile ----------------------------------------------------------------

    def open(
        self, folder: Path, scanned: Sequence[Item] | None = None, *, prune_missing: bool = True
    ) -> FolderSession:
        """Create or load the session for ``folder`` and reconcile it with a scan.

        If ``scanned`` is not given, the folder is scanned here. ``prune_missing=False`` is used
        for rescans while the folder stays open, so items that went missing during this session
        stay visible (contracts/session-store.md, reconciliation).
        """
        if scanned is None:
            from laica.core.scanner import scan_folder

            scanned = scan_folder(folder)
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
                # Prune items that were already missing at the previous open.
                c.execute("DELETE FROM item WHERE folder_path=? AND missing=1", (fkey,))
            stored_rows = {
                r["base_key"]: r
                for r in c.execute("SELECT * FROM item WHERE folder_path=?", (fkey,))
            }
            stored_files: dict[str, list[sqlite3.Row]] = {}
            for r in c.execute("SELECT * FROM item_file WHERE folder_path=?", (fkey,)):
                stored_files.setdefault(r["base_key"], []).append(r)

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
                items.append(missing_item)

            srow = c.execute("SELECT * FROM folder_session WHERE folder_path=?", (fkey,)).fetchone()

        session = FolderSession(folder_path=folder, items=items, is_new=is_new)
        if srow is not None:
            session.sort_order = SortOrder(srow["sort_order"])
            session.last_selected_key = srow["last_selected_key"]
            session.restore_decision = RestoreDecision(srow["restore_decision"])
            session.restored_from = srow["restored_from"]
            session.opened_at = _parse_dt(srow["opened_at"])
            session.updated_at = _parse_dt(srow["updated_at"])
        return session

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

    # -- settings ------------------------------------------------------------------------

    def get_setting(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM preference WHERE key=?", (key,)).fetchone()
        if row is not None:
            return str(row["value"])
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
