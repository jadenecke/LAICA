"""SessionStore basics (T012): schema, reconciliation, read-only mode, settings, durability."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from laica.core.models import Mark, SortOrder
from laica.core.session_store import SCHEMA_VERSION, SessionStore
from tests.helpers.files import item_from_files, touch_files


def _scan(folder: Path, keys: list[str]):
    return [item_from_files(folder, k) for k in keys]


def test_schema_is_created_with_version(tmp_path: Path) -> None:
    s = SessionStore(tmp_path / "s.sqlite3")
    s.close()
    conn = sqlite3.connect(tmp_path / "s.sqlite3")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"folder_session", "item", "item_file", "preference"} <= tables
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_new_folder_inserts_items_unmarked(store: SessionStore, photo_dir: Path) -> None:
    touch_files(photo_dir, ["IMG_1.JPG", "IMG_1.CR3", "IMG_2.JPG"])
    session = store.open(photo_dir, _scan(photo_dir, ["img_1", "img_2"]))
    assert session.is_new
    assert {it.base_key for it in session.items} == {"img_1", "img_2"}
    assert all(it.mark is Mark.NONE and it.rating == 0 for it in session.items)
    assert store.stored_marks(photo_dir) == {"img_1": (Mark.NONE, 0), "img_2": (Mark.NONE, 0)}
    again = store.open(photo_dir, _scan(photo_dir, ["img_1", "img_2"]))
    assert not again.is_new


def test_missing_items_are_flagged_then_pruned(store: SessionStore, photo_dir: Path) -> None:
    touch_files(photo_dir, ["A.JPG", "B.JPG"])
    store.open(photo_dir, _scan(photo_dir, ["a", "b"]))
    (photo_dir / "B.JPG").unlink()
    session = store.open(photo_dir, _scan(photo_dir, ["a"]))
    missing = [it for it in session.items if it.missing]
    assert [it.base_key for it in missing] == ["b"]
    session = store.open(photo_dir, _scan(photo_dir, ["a"]))
    assert [it.base_key for it in session.items] == ["a"]


def test_reappearing_item_clears_missing_flag(store: SessionStore, photo_dir: Path) -> None:
    touch_files(photo_dir, ["A.JPG"])
    store.open(photo_dir, _scan(photo_dir, ["a"]))
    (photo_dir / "A.JPG").unlink()
    store.open(photo_dir, [])
    touch_files(photo_dir, ["A.JPG"])
    session = store.open(photo_dir, _scan(photo_dir, ["a"]))
    assert [(it.base_key, it.missing) for it in session.items] == [("a", False)]
    session = store.open(photo_dir, _scan(photo_dir, ["a"]))
    assert [it.base_key for it in session.items] == ["a"]


def test_changed_files_clear_cached_metadata(store: SessionStore, photo_dir: Path) -> None:
    touch_files(photo_dir, ["A.JPG"])
    store.open(photo_dir, _scan(photo_dir, ["a"]))
    key = store.key(photo_dir)
    with store._tx() as c:  # simulate cached metadata
        c.execute("UPDATE item SET full_width=100, fingerprint='x' WHERE folder_path=?", (key,))
    s1 = store.open(photo_dir, _scan(photo_dir, ["a"]))
    assert s1.items[0].full_width == 100 and s1.items[0].fingerprint == "x"
    touch_files(photo_dir, ["A.JPG"], size=99)  # different size → changed
    s2 = store.open(photo_dir, _scan(photo_dir, ["a"]))
    assert s2.items[0].full_width is None and s2.items[0].fingerprint is None


def test_view_state_round_trip(store: SessionStore, photo_dir: Path) -> None:
    touch_files(photo_dir, ["A.JPG"])
    store.open(photo_dir, _scan(photo_dir, ["a"]))
    store.save_view_state(photo_dir, "a", SortOrder.FILE_NAME)
    s = store.open(photo_dir, _scan(photo_dir, ["a"]))
    assert s.last_selected_key == "a" and s.sort_order is SortOrder.FILE_NAME


def test_settings_defaults_and_round_trip(store: SessionStore) -> None:
    assert store.get_int("thumbnail_size") == 192
    assert store.get_bool("auto_advance") is True
    assert store.get_bool("full_raw_zoom") is False
    store.set_setting("full_raw_zoom", "true")
    store.set_setting("thumbnail_size", "320")
    assert store.get_bool("full_raw_zoom") is True
    assert store.get_int("thumbnail_size") == 320


def test_newer_schema_opens_read_only_and_is_not_overwritten(tmp_path: Path, photo_dir: Path) -> None:
    db = tmp_path / "s.sqlite3"
    conn = sqlite3.connect(db)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.execute("CREATE TABLE future(x)")
    conn.commit()
    conn.close()
    before = db.read_bytes()
    s = SessionStore(db)
    assert s.read_only
    touch_files(photo_dir, ["A.JPG"])
    s.set_setting("thumbnail_size", "256")  # silently not persisted
    s.close()
    assert db.read_bytes() == before


def test_writes_are_durable_across_connections(tmp_path: Path, photo_dir: Path) -> None:
    db = tmp_path / "s.sqlite3"
    s = SessionStore(db)
    touch_files(photo_dir, ["A.JPG"])
    s.open(photo_dir, _scan(photo_dir, ["a"]))
    s.set_setting("thumbnail_size", "256")
    # A second connection sees committed data while the first is still open.
    other = SessionStore(db)
    assert other.get_int("thumbnail_size") == 256
    assert "a" in other.stored_marks(photo_dir)
    other.close()
    s.close()
    assert os.path.exists(db)
