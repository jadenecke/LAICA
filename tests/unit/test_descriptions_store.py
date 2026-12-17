"""Catalog schema v6/v7 (feature 010, T010): upgrade from v5 keeps everything; descriptions round-trip;
a changed signature or model means "not described"."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np

from laica.core import session_store
from laica.core.descriptions import MODEL_ID, VECTOR_MODEL_ID, DescriptionIndex, pack, unpack
from laica.core.models import Mark
from laica.core.session_store import SCHEMA_V1, SCHEMA_VERSION, SessionStore
from tests.helpers.descriptions import axis, toward
from tests.helpers.files import touch_files


def _v5_catalog(db: Path, folder: Path) -> None:
    s = session_store
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA_V1 + s._SCHEMA_V2 + s._SCHEMA_V3 + s._SCHEMA_V4 + s._SCHEMA_V5)  # noqa: SLF001
    s._migrate_v4(conn)  # noqa: SLF001
    key = SessionStore.key(folder)
    now = "2026-01-01T00:00:00+00:00"
    conn.execute("INSERT INTO folder_session(folder_path, opened_at, updated_at) VALUES (?,?,?)", (key, now, now))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)", (key, "a", "KEEP", 4))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)", (key, "b", "NONE", 0))
    conn.execute("INSERT INTO item_subjects VALUES (?,?,?,?,?)", (key, "a", "sig", 1, b"s"))
    conn.execute("PRAGMA user_version = 5")
    conn.commit()
    conn.close()


def _store(tmp_path: Path) -> tuple[SessionStore, Path]:
    db, folder = tmp_path / "s.sqlite3", tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg"])
    _v5_catalog(db, folder)
    return SessionStore(db), folder


def test_v5_catalog_is_upgraded_in_place(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    assert SCHEMA_VERSION == 7 and not store.read_only
    assert store.stored_marks(folder) == {"a": (Mark.KEEP, 4), "b": (Mark.NONE, 0)}
    assert store.load_subjects(folder) == {"a": ("sig", 1, b"s")}
    assert store.load_descriptions(folder) == {}
    store.close()
    conn = sqlite3.connect(tmp_path / "s.sqlite3")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 7
    conn.close()


def test_descriptions_round_trip(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    v = toward(axis(3), 0.7)
    store.save_descriptions(folder, [("a", "s1", MODEL_ID, pack(v), "A dog.", "A brown dog on grass."),
                                     ("zz", "x", MODEL_ID, pack(v), "x", "")])
    rows = store.load_descriptions(folder)
    assert set(rows) == {"a"}
    sig, model, blob, caption, detail = rows["a"]
    assert (sig, model, caption, detail) == ("s1", MODEL_ID, "A dog.", "A brown dog on grass.")
    assert len(blob) == 512 * 2
    assert float(unpack(blob) @ v) > 0.999


def test_changed_signature_or_model_is_not_described(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    store.save_descriptions(folder, [("a", "s1", MODEL_ID, pack(axis(1)), "A.", ""),
                                     ("b", "s2", "old-model", pack(axis(2)), "B.", "")])
    idx = DescriptionIndex.from_rows(store.load_descriptions(folder), {"a": "s1", "b": "s2"})
    assert idx.keys == ["a"]
    idx = DescriptionIndex.from_rows(store.load_descriptions(folder), {"a": "changed", "b": "s2"})
    assert len(idx) == 0


def test_a_vector_only_row_is_a_photo_without_sentences_yet(tmp_path: Path) -> None:
    """Feature 011, two passes: the first pass stores the vector alone; the second completes it."""
    store, folder = _store(tmp_path)
    store.save_descriptions(folder, [("a", "s1", VECTOR_MODEL_ID, pack(axis(1)), "", "")])
    idx = DescriptionIndex.from_rows(store.load_descriptions(folder), {"a": "s1"})
    assert "a" in idx and not idx.captioned("a") and idx.caption_of("a") is None
    assert float(idx.vector_of("a") @ axis(1)) > 0.999  # type: ignore[operator]
    idx.set_caption("a", "A dog.", "A dog on grass.")
    assert idx.captioned("a") and idx.caption_of("a") == "A dog." and idx.detail_of("a") == "A dog on grass."
    store.save_descriptions(folder, [("a", "s1", MODEL_ID, pack(axis(1)), "A dog.", "A dog on grass.")])
    assert DescriptionIndex.from_rows(store.load_descriptions(folder), {"a": "s1"}).captioned("a")


def test_forget_folder_removes_descriptions(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    store.save_descriptions(folder, [("a", "s1", MODEL_ID, pack(np.ones(512)), "A.", "")])
    store.forget_folder(folder)
    assert store.load_descriptions(folder) == {}


def test_v6_catalog_gets_the_detail_column(tmp_path: Path) -> None:
    """A v6 catalog (descriptions without detail) is upgraded; its rows load with "" and an older
    model id, so they are described again."""
    store, folder = _store(tmp_path)
    store.close()
    conn = sqlite3.connect(tmp_path / "s.sqlite3")
    conn.execute("ALTER TABLE item_description DROP COLUMN detail")
    fkey = conn.execute("SELECT folder_path FROM item LIMIT 1").fetchone()[0]
    conn.execute("INSERT INTO item_description VALUES (?,?,?,?,?,?)",
                 (fkey, "a", "s1", "old:1", pack(axis(1)), "A."))
    conn.execute("PRAGMA user_version = 6")
    conn.commit()
    conn.close()
    store = SessionStore(tmp_path / "s.sqlite3")
    assert store.load_descriptions(folder)["a"][3:] == ("A.", "")
    assert len(DescriptionIndex.from_rows(store.load_descriptions(folder), {"a": "s1"})) == 0
    store.close()
