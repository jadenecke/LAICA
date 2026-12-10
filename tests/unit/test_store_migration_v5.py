"""Catalog schema v5 (feature 007, T009): upgrade from v4 keeps everything; subjects and subject
focus round-trip; forgetting a folder removes them."""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path

from laica.core import session_store
from laica.core.models import Mark
from laica.core.session_store import SCHEMA_V1, SCHEMA_VERSION, SessionStore
from tests.helpers.files import touch_files


def _v4_catalog(db: Path, folder: Path) -> None:
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA_V1 + session_store._SCHEMA_V2 + session_store._SCHEMA_V3  # noqa: SLF001
                       + session_store._SCHEMA_V4)  # noqa: SLF001
    session_store._migrate_v4(conn)  # noqa: SLF001
    key = SessionStore.key(folder)
    now = "2026-01-01T00:00:00+00:00"
    conn.execute("INSERT INTO folder_session(folder_path, opened_at, updated_at) VALUES (?,?,?)", (key, now, now))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)", (key, "a", "KEEP", 4))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)", (key, "b", "NONE", 0))
    conn.execute("INSERT INTO item_quality VALUES (?,?,?,?,?)", (key, "a", "sig", 2, b"q"))
    conn.execute("PRAGMA user_version = 4")
    conn.commit()
    conn.close()


def _store(tmp_path: Path) -> tuple[SessionStore, Path]:
    db, folder = tmp_path / "s.sqlite3", tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg"])
    _v4_catalog(db, folder)
    return SessionStore(db), folder


def test_v4_catalog_is_upgraded_in_place(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    assert SCHEMA_VERSION >= 5 and not store.read_only
    assert store.stored_marks(folder) == {"a": (Mark.KEEP, 4), "b": (Mark.NONE, 0)}
    assert store.load_qualities(folder) == {"a": ("sig", 2, b"q")}
    assert store.load_subjects(folder) == {} and store.load_subject_focus(folder) == {}
    store.close()
    conn = sqlite3.connect(tmp_path / "s.sqlite3")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    conn.close()


def test_subjects_round_trip(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    store.save_subjects(folder, [("a", "a.jpg:1:2", 1, b"\x01\x02"), ("zz", "x", 1, b"x")])  # unknown key skipped
    assert store.load_subjects(folder) == {"a": ("a.jpg:1:2", 1, b"\x01\x02")}
    store.save_subjects(folder, [("a", "a.jpg:9:9", 2, b"\x03")])
    assert store.load_subjects(folder)["a"] == ("a.jpg:9:9", 2, b"\x03")


def test_subject_focus_round_trip_with_nan(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    store.save_subject_focus(folder, [("a", "s1", 0.25), ("b", "s2", math.nan)])
    got = store.load_subject_focus(folder)
    assert got["a"] == ("s1", 0.25)
    assert got["b"][0] == "s2" and math.isnan(got["b"][1])


def test_forget_folder_removes_subjects(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    store.save_subjects(folder, [("a", "s", 1, b"x")])
    store.save_subject_focus(folder, [("a", "s", 0.5)])
    store.forget_folder(folder)
    assert store.load_subjects(folder) == {} and store.load_subject_focus(folder) == {}
