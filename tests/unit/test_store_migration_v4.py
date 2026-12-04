"""Catalog schema v4 (feature 006, T005): upgrade from v3 keeps everything; quality measurements,
answers to removal suggestions and the per-group duplicate switch round-trip."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from laica.core import session_store
from laica.core.models import Mark, SuggestionState, SuggestionStatus
from laica.core.session_store import SCHEMA_V1, SCHEMA_VERSION, SessionStore
from tests.helpers.files import touch_files


def _v3_catalog(db: Path, folder: Path) -> None:
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA_V1 + session_store._SCHEMA_V2 + session_store._SCHEMA_V3)  # noqa: SLF001
    key = SessionStore.key(folder)
    now = "2026-01-01T00:00:00+00:00"
    conn.execute("INSERT INTO folder_session(folder_path, opened_at, updated_at) VALUES (?,?,?)", (key, now, now))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)", (key, "a", "KEEP", 4))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)", (key, "b", "NONE", 0))
    conn.execute("INSERT INTO photo_group VALUES (?,?,?,?,?,?,?)", ("g1", key, "Heron", "USER", None, now, now))
    conn.execute("INSERT INTO group_member VALUES (?,?,?,?)", (key, "a", "g1", 0))
    conn.execute("INSERT INTO group_member VALUES (?,?,?,?)", (key, "b", "g1", 1))
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()


def _store(tmp_path: Path) -> tuple[SessionStore, Path]:
    db, folder = tmp_path / "s.sqlite3", tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg"])
    _v3_catalog(db, folder)
    return SessionStore(db), folder


def test_v3_catalog_is_upgraded_in_place(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    assert SCHEMA_VERSION >= 4 and not store.read_only
    assert store.stored_marks(folder) == {"a": (Mark.KEEP, 4), "b": (Mark.NONE, 0)}
    assert [g.members for g in store.load_groups(folder)] == [("a", "b")]
    assert store.dup_check_groups(folder) == set()  # default off
    assert store.load_qualities(folder) == {} and store.suggestion_states(folder) == {}
    store.close()
    conn = sqlite3.connect(tmp_path / "s.sqlite3")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    conn.close()


def test_qualities_round_trip(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    store.save_qualities(folder, [("a", "a.jpg:1:2", 1, b"\x01\x02"), ("zz", "x", 1, b"x")])  # unknown key skipped
    assert store.load_qualities(folder) == {"a": ("a.jpg:1:2", 1, b"\x01\x02")}
    store.save_qualities(folder, [("a", "a.jpg:9:9", 2, b"\x03")])
    assert store.load_qualities(folder)["a"] == ("a.jpg:9:9", 2, b"\x03")


def test_suggestion_states_round_trip_and_removal(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    dismissed = SuggestionState(SuggestionStatus.DISMISSED, ("BLURRED", "SUBJECT_SOFT"), "sig-a")
    confirmed = SuggestionState(SuggestionStatus.CONFIRMED, ("BLACK",), "sig-b")
    store.save_suggestion_states(folder, {"a": dismissed, "b": confirmed})
    assert store.suggestion_states(folder) == {"a": dismissed, "b": confirmed}
    store.save_suggestion_states(folder, {"a": None})
    assert store.suggestion_states(folder) == {"b": confirmed}


def test_dup_check_switch(tmp_path: Path) -> None:
    store, folder = _store(tmp_path)
    store.set_dup_check(folder, ["g1"], True)
    assert store.dup_check_groups(folder) == {"g1"}
    g = store.load_groups(folder)[0]
    store.save_groups(folder, [g])  # rewriting the group (rename etc.) keeps the switch
    assert store.dup_check_groups(folder) == {"g1"}
    store.set_dup_check(folder, ["g1"], False)
    assert store.dup_check_groups(folder) == set()


def test_new_catalog_has_the_column(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "new.sqlite3")
    cols = {r[1] for r in store._conn.execute("PRAGMA table_info(photo_group)")}  # noqa: SLF001
    assert "dup_check" in cols
