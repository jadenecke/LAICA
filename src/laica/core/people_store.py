"""The people database (feature 005, research F7, data-model.md, contracts/privacy-and-deletion.md).

All face data lives in one separate SQLite file, ``people.sqlite3``, in LAICA's per-user data
directory — never in photo folders, never in the culling catalog. Rows of removed data are
overwritten (``secure_delete``) and the WAL is truncated; "clear all" deletes the files.

Thread-safe like ``SessionStore``: one connection guarded by a lock.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from laica.core.anonymous import META_SCHEMA
from laica.core.models import ExampleFace, Face, FaceState, Person

PEOPLE_SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS person (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    name_key    TEXT NOT NULL UNIQUE,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS example_face (
    person_id  TEXT NOT NULL REFERENCES person(id) ON DELETE CASCADE,
    position   INTEGER NOT NULL,
    vector     BLOB NOT NULL,
    year       INTEGER,
    source     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (person_id, position)
);

CREATE TABLE IF NOT EXISTS face (
    id          INTEGER PRIMARY KEY,
    folder      TEXT NOT NULL,
    item        TEXT NOT NULL,
    signature   TEXT NOT NULL,
    box         TEXT NOT NULL,
    landmarks   TEXT NOT NULL,
    score       REAL NOT NULL,
    vector      BLOB NOT NULL,
    crop        BLOB,
    state       TEXT NOT NULL CHECK (state IN ('UNNAMED','SUGGESTED','NAMED','CONFIRMED','IGNORED')),
    person_id   TEXT REFERENCES person(id) ON DELETE SET NULL,
    similarity  REAL
);

CREATE INDEX IF NOT EXISTS face_folder ON face(folder, item);
CREATE INDEX IF NOT EXISTS face_person ON face(person_id);

CREATE TABLE IF NOT EXISTS analysed_item (
    folder     TEXT NOT NULL,
    item       TEXT NOT NULL,
    signature  TEXT NOT NULL,
    PRIMARY KEY (folder, item)
);

CREATE TABLE IF NOT EXISTS rejection (
    face_id    INTEGER NOT NULL REFERENCES face(id) ON DELETE CASCADE,
    person_id  TEXT NOT NULL REFERENCES person(id) ON DELETE CASCADE,
    PRIMARY KEY (face_id, person_id)
);

CREATE TABLE IF NOT EXISTS folder_analysis (
    folder      TEXT PRIMARY KEY,
    version     INTEGER NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS people_setting (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""

SETTING_DEFAULTS = {"faces.enabled": "true", "faces.consent": "unknown"}
CONSENT_VALUES = ("unknown", "given", "declined")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def name_key(name: str) -> str:
    """Case-insensitive identity of a person's name (data-model.md Person.name)."""
    return " ".join(name.split()).casefold()


class PeopleStore:
    """Faces and people. Feature 013: ``embedded`` keeps the tables inside an anonymous dataset file
    (rollback journal; the schema version in ``dataset_meta``, since ``user_version`` belongs to
    the catalog)."""

    def __init__(self, path: Path, *, embedded: bool = False) -> None:
        self.path = Path(path)
        self.embedded = embedded
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._settings: dict[str, str] = {}
        self._conn = self._connect()

    # -- connection ------------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=30)
        if self.embedded:
            conn.execute("PRAGMA journal_mode=DELETE")
            conn.execute("PRAGMA synchronous=FULL")
        else:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA secure_delete=ON")  # removed rows are overwritten (FR-019)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(_SCHEMA)
        if self.embedded:
            conn.execute(META_SCHEMA)
            conn.execute("INSERT INTO dataset_meta(key, value) VALUES ('people_schema', ?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(PEOPLE_SCHEMA_VERSION),))
        else:
            conn.execute(f"PRAGMA user_version = {PEOPLE_SCHEMA_VERSION}")
        conn.row_factory = sqlite3.Row
        return conn

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def _scrub(self) -> None:
        """After removing data: no copy may remain in the WAL (contracts/privacy-and-deletion.md)."""
        with self._lock:
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    # -- settings --------------------------------------------------------------------------

    def setting(self, key: str) -> str:
        # Read on every suggestion rebuild, once per photo: kept in memory (only ``set_setting``
        # writes the table).
        cached = self._settings.get(key)
        if cached is not None:
            return cached
        with self._lock:
            row = self._conn.execute("SELECT value FROM people_setting WHERE key=?", (key,)).fetchone()
        value = row["value"] if row else SETTING_DEFAULTS[key]
        self._settings[key] = value
        return value

    def set_setting(self, key: str, value: str) -> None:
        if key not in SETTING_DEFAULTS:
            raise KeyError(key)
        if key == "faces.consent" and value not in CONSENT_VALUES:
            raise ValueError(value)
        with self._tx() as c:
            c.execute("INSERT OR REPLACE INTO people_setting(key, value) VALUES (?,?)", (key, value))
        self._settings[key] = value

    @property
    def enabled(self) -> bool:
        return self.setting("faces.enabled") == "true"

    @property
    def consent(self) -> str:
        return self.setting("faces.consent")

    # -- persons ---------------------------------------------------------------------------

    def persons(self) -> list[Person]:
        with self._lock:
            rows = self._conn.execute("SELECT id, name FROM person ORDER BY name_key").fetchall()
        return [Person(r["id"], r["name"]) for r in rows]

    def person_by_name(self, name: str) -> Person | None:
        with self._lock:
            r = self._conn.execute("SELECT id, name FROM person WHERE name_key=?", (name_key(name),)).fetchone()
        return Person(r["id"], r["name"]) if r else None

    def new_person(self, name: str) -> Person:
        return Person(uuid.uuid4().hex, name)

    def save_persons(self, persons: Sequence[Person], removed_ids: Sequence[str] = (),
                     merged_into: Mapping[str, str] | None = None) -> None:
        """Create or rename persons; ``removed_ids`` are removed persons (their example faces go
        with them). Their faces in other folders go to the person in ``merged_into`` or become
        unnamed again (the caller saves the open folder's faces afterwards)."""
        now = _now()
        merged_into = merged_into or {}
        with self._tx() as c:
            for pid in removed_ids:
                keep = merged_into.get(pid)
                if keep is not None:
                    c.execute("UPDATE face SET person_id=? WHERE person_id=?", (keep, pid))
                    c.execute("UPDATE OR IGNORE rejection SET person_id=? WHERE person_id=?", (keep, pid))
                else:
                    c.execute("UPDATE face SET state='UNNAMED', person_id=NULL, similarity=NULL "
                              "WHERE person_id=? AND state!='IGNORED'", (pid,))
                    c.execute("UPDATE face SET person_id=NULL WHERE person_id=?", (pid,))
                c.execute("DELETE FROM person WHERE id=?", (pid,))
            for p in persons:
                c.execute(
                    "INSERT INTO person(id, name, name_key, created_at, updated_at) VALUES (?,?,?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET name=excluded.name, name_key=excluded.name_key, "
                    "updated_at=excluded.updated_at",
                    (p.id, p.name, name_key(p.name), now, now),
                )

    def person_record(self, person_id: str) -> dict[str, object]:
        """Everything stored about one person, as plain rows (the "stored data" view, FR-016):
        the person, its example faces, the folder faces linked to it and its rejections."""
        with self._lock:
            c = self._conn
            person = c.execute("SELECT * FROM person WHERE id=?", (person_id,)).fetchone()
            examples = c.execute("SELECT * FROM example_face WHERE person_id=? ORDER BY position",
                                 (person_id,)).fetchall()
            faces = c.execute("SELECT * FROM face WHERE person_id=? ORDER BY folder, item, id",
                              (person_id,)).fetchall()
            rejections = c.execute(
                "SELECT r.face_id, f.folder, f.item FROM rejection r LEFT JOIN face f ON f.id = r.face_id "
                "WHERE r.person_id=? ORDER BY f.folder, f.item", (person_id,)).fetchall()
        return {
            "person": dict(person) if person is not None else None,
            "examples": [dict(r) for r in examples],
            "faces": [dict(r) for r in faces],
            "rejections": [dict(r) for r in rejections],
            "path": str(self.path),
        }

    def person_folders(self, person_id: str) -> list[tuple[str, int]]:
        """``(folder, number of photos)`` where the person counts (named, confirmed, suggested)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT folder, COUNT(DISTINCT item) AS n FROM face WHERE person_id=? AND state!='IGNORED' "
                "GROUP BY folder ORDER BY folder", (person_id,)).fetchall()
        return [(r["folder"], r["n"]) for r in rows]

    def person_faces(self, person_id: str) -> list[Face]:
        """The person's faces in every folder (not ignored), with their crops (the People window)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM face WHERE person_id=? AND state!='IGNORED' ORDER BY folder, item, id",
                (person_id,)).fetchall()
        return [self._face(r) for r in rows]

    def person_crop(self, person_id: str) -> bytes | None:
        """A sample face crop of the person from any folder (the best detection)."""
        with self._lock:
            r = self._conn.execute(
                "SELECT crop FROM face WHERE person_id=? AND crop IS NOT NULL AND state IN ('NAMED','CONFIRMED') "
                "ORDER BY score DESC LIMIT 1", (person_id,)).fetchone()
            if r is None:
                r = self._conn.execute(
                    "SELECT crop FROM face WHERE person_id=? AND crop IS NOT NULL AND state!='IGNORED' "
                    "ORDER BY score DESC LIMIT 1", (person_id,)).fetchone()
        return bytes(r["crop"]) if r is not None else None

    def face_counts(self) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT person_id, COUNT(*) AS n FROM face WHERE person_id IS NOT NULL GROUP BY person_id"
            ).fetchall()
        return {r["person_id"]: r["n"] for r in rows}

    # -- example faces ---------------------------------------------------------------------

    def examples(self) -> dict[str, list[ExampleFace]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM example_face ORDER BY person_id, position").fetchall()
        out: dict[str, list[ExampleFace]] = {}
        for r in rows:
            out.setdefault(r["person_id"], []).append(
                ExampleFace(r["person_id"], bytes(r["vector"]), r["year"], r["source"]))
        return out

    def set_examples(self, person_id: str, examples: Sequence[ExampleFace]) -> None:
        with self._tx() as c:
            c.execute("DELETE FROM example_face WHERE person_id=?", (person_id,))
            c.executemany(
                "INSERT INTO example_face(person_id, position, vector, year, source) VALUES (?,?,?,?,?)",
                [(person_id, i, e.vector, e.year, e.source) for i, e in enumerate(examples)],
            )

    # -- faces of a folder -----------------------------------------------------------------

    @staticmethod
    def _face(r: sqlite3.Row) -> Face:
        return Face(
            id=r["id"], folder=r["folder"], item=r["item"], signature=r["signature"],
            box=tuple(json.loads(r["box"])), landmarks=tuple(json.loads(r["landmarks"])),
            score=r["score"], vector=bytes(r["vector"]), crop=bytes(r["crop"]) if r["crop"] is not None else None,
            state=FaceState(r["state"]), person_id=r["person_id"], similarity=r["similarity"],
        )

    def faces(self, folder: str, signatures: Mapping[str, str] | None = None) -> list[Face]:
        """The folder's faces; with ``signatures`` (item → signature), faces and analysis records
        of changed or vanished items are removed first (their photos are analysed again)."""
        if signatures is not None:
            self._drop_stale(folder, signatures)
        with self._lock:
            rows = self._conn.execute("SELECT * FROM face WHERE folder=? ORDER BY id", (folder,)).fetchall()
        return [self._face(r) for r in rows]

    def _drop_stale(self, folder: str, signatures: Mapping[str, str]) -> None:
        with self._lock:
            stored = self._conn.execute("SELECT item, signature FROM analysed_item WHERE folder=?",
                                        (folder,)).fetchall()
        stale = [r["item"] for r in stored if signatures.get(r["item"]) != r["signature"]]
        if not stale:
            return
        with self._tx() as c:
            c.executemany("DELETE FROM face WHERE folder=? AND item=?", [(folder, k) for k in stale])
            c.executemany("DELETE FROM analysed_item WHERE folder=? AND item=?", [(folder, k) for k in stale])
        self._scrub()

    def analysed(self, folder: str) -> dict[str, str]:
        """Item → signature of the folder's analysed photos (with or without faces)."""
        with self._lock:
            rows = self._conn.execute("SELECT item, signature FROM analysed_item WHERE folder=?",
                                      (folder,)).fetchall()
        return {r["item"]: r["signature"] for r in rows}

    def add_analysis(self, folder: str, results: Sequence[tuple[str, str, Sequence[Face]]], version: int) -> list[Face]:
        """Store analysis results ``(item, signature, faces)``; faces get their ids here.
        Replaces earlier faces of those items. Returns the stored faces."""
        out: list[Face] = []
        with self._tx() as c:
            for item, signature, found in results:
                c.execute("DELETE FROM face WHERE folder=? AND item=?", (folder, item))
                c.execute("INSERT OR REPLACE INTO analysed_item(folder, item, signature) VALUES (?,?,?)",
                          (folder, item, signature))
                for f in found:
                    cur = c.execute(
                        "INSERT INTO face(folder, item, signature, box, landmarks, score, vector, crop, state, "
                        "person_id, similarity) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (folder, item, signature, json.dumps(list(f.box)), json.dumps(list(f.landmarks)),
                         f.score, f.vector, f.crop, f.state.value, f.person_id, f.similarity))
                    out.append(Face(int(cur.lastrowid or 0), folder, item, signature, f.box, f.landmarks, f.score,
                                    f.vector, f.crop, f.state, f.person_id, f.similarity))
            c.execute("INSERT OR REPLACE INTO folder_analysis(folder, version, updated_at) VALUES (?,?,?)",
                      (folder, version, _now()))
        return out

    def save_faces(self, faces: Iterable[Face]) -> None:
        """Write states / persons of existing faces (edits, recognition)."""
        with self._tx() as c:
            c.executemany(
                "UPDATE face SET state=?, person_id=?, similarity=? WHERE id=?",
                [(f.state.value, f.person_id, f.similarity, f.id) for f in faces],
            )

    # -- rejections ------------------------------------------------------------------------

    def rejections(self, face_ids: Iterable[int] | None = None) -> set[tuple[int, str]]:
        with self._lock:
            rows = self._conn.execute("SELECT face_id, person_id FROM rejection").fetchall()
        wanted = set(face_ids) if face_ids is not None else None
        return {(r["face_id"], r["person_id"]) for r in rows if wanted is None or r["face_id"] in wanted}

    def add_rejections(self, pairs: Iterable[tuple[int, str]]) -> None:
        with self._tx() as c:
            c.executemany("INSERT OR IGNORE INTO rejection(face_id, person_id) VALUES (?,?)", list(pairs))

    def remove_rejections(self, pairs: Iterable[tuple[int, str]]) -> None:
        with self._tx() as c:
            c.executemany("DELETE FROM rejection WHERE face_id=? AND person_id=?", list(pairs))

    def merge_person(self, keep_id: str, other_id: str, examples: Sequence[ExampleFace]) -> int:
        """Library merge (all folders, confirmed, not undoable): ``other``'s faces and rejections go
        to ``keep``, which gets ``examples``; ``other`` is removed. Returns the faces moved."""
        with self._tx() as c:
            n = c.execute("UPDATE face SET person_id=? WHERE person_id=?", (keep_id, other_id)).rowcount
            c.execute("UPDATE OR IGNORE rejection SET person_id=? WHERE person_id=?", (keep_id, other_id))
            c.execute("DELETE FROM person WHERE id=?", (other_id,))
            c.execute("DELETE FROM example_face WHERE person_id=?", (keep_id,))
            c.executemany(
                "INSERT INTO example_face(person_id, position, vector, year, source) VALUES (?,?,?,?,?)",
                [(keep_id, i, e.vector, e.year, e.source) for i, e in enumerate(examples)],
            )
        self._scrub()
        return int(n)

    # -- deletion (data-model.md "Deletion guarantees"; not undoable) -------------------------

    def delete_person(self, person_id: str) -> dict[str, int]:
        """Remove the person, its example faces, rejections and every face linked to it; those
        photos are analysed again later (their faces come back unnamed)."""
        with self._tx() as c:
            linked = c.execute("SELECT folder, item FROM face WHERE person_id=?", (person_id,)).fetchall()
            folders = {r["folder"] for r in linked}
            examples = c.execute("SELECT COUNT(*) FROM example_face WHERE person_id=?", (person_id,)).fetchone()[0]
            c.execute("DELETE FROM face WHERE person_id=?", (person_id,))
            c.executemany("DELETE FROM analysed_item WHERE folder=? AND item=?",
                          [(r["folder"], r["item"]) for r in linked])
            c.execute("DELETE FROM person WHERE id=?", (person_id,))
        self._scrub()
        return {"faces": len(linked), "folders": len(folders), "examples": examples}

    def clear_folder(self, folder: str) -> int:
        """Remove every face and analysis record of the folder; persons keep their examples."""
        with self._tx() as c:
            n = c.execute("SELECT COUNT(*) FROM face WHERE folder=?", (folder,)).fetchone()[0]
            c.execute("DELETE FROM face WHERE folder=?", (folder,))
            c.execute("DELETE FROM analysed_item WHERE folder=?", (folder,))
            c.execute("DELETE FROM folder_analysis WHERE folder=?", (folder,))
        self._scrub()
        return int(n)

    def clear_all(self) -> dict[str, int]:
        """Remove all persons and faces of all folders and rebuild the database file (``VACUUM``
        rewrites it completely; the WAL is truncated), so no old content remains. Settings are
        kept (they hold no personal data). No file is removed: only finalize and export may do
        that (project rule)."""
        with self._tx() as c:
            counts = {
                "persons": c.execute("SELECT COUNT(*) FROM person").fetchone()[0],
                "faces": c.execute("SELECT COUNT(*) FROM face").fetchone()[0],
            }
            for table in ("rejection", "example_face", "face", "analysed_item", "folder_analysis", "person"):
                c.execute(f"DELETE FROM {table}")  # noqa: S608 - fixed table names
        with self._lock:
            self._conn.execute("VACUUM")
        self._scrub()
        return counts
