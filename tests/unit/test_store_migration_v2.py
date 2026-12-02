"""Catalog schema v2 (feature 003, T004): upgrade from v1, new tables, round trips, cascades."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from laica.core.models import Group, GroupOrigin, Mark
from laica.core.session_store import SCHEMA_V1, SCHEMA_VERSION, SessionStore
from laica.core.similarity import Descriptor
from tests.helpers.files import touch_files


def _v1_catalog(db: Path, folder: Path) -> None:
    """A catalog as feature 001/002 wrote it, with one folder and two decided items."""
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA_V1)
    key = SessionStore.key(folder)
    conn.execute("INSERT INTO folder_session(folder_path, opened_at, updated_at) VALUES (?,?,?)",
                 (key, "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)",
                 (key, "a", "KEEP", 4))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)",
                 (key, "b", "REJECT", 0))
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()


def _tables(db: Path) -> set[str]:
    conn = sqlite3.connect(db)
    try:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()


def test_v1_catalog_is_upgraded_in_place(tmp_path: Path) -> None:
    db = tmp_path / "s.sqlite3"
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg"])
    _v1_catalog(db, folder)
    store = SessionStore(db)
    assert not store.read_only
    assert store.stored_marks(folder) == {"a": (Mark.KEEP, 4), "b": (Mark.REJECT, 0)}
    store.close()
    assert SCHEMA_VERSION >= 2
    conn = sqlite3.connect(db)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    conn.close()
    assert {"photo_group", "group_member", "item_descriptor", "export_log"} <= _tables(db)


def test_newer_catalog_still_opens_read_only(tmp_path: Path) -> None:
    db = tmp_path / "s.sqlite3"
    SessionStore(db).close()
    conn = sqlite3.connect(db)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.commit()
    conn.close()
    store = SessionStore(db)
    assert store.read_only
    store.close()


def _group(folder: Path, gid: str, members: tuple[str, ...], name: str | None = None,
           origin: GroupOrigin = GroupOrigin.SUGGESTED) -> Group:
    return Group(gid, SessionStore.key(folder), name, origin, members, date(2026, 6, 1))


def test_groups_round_trip_and_replace(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg", "c.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    store.open(folder)
    g1 = _group(folder, "g1", ("a", "b"), "Heron", GroupOrigin.USER)
    g2 = _group(folder, "g2", ("c",))
    store.save_groups(folder, [g1, g2])
    assert sorted(store.load_groups(folder), key=lambda g: g.id) == [g1, g2]
    # Moving c into g1 and deleting the emptied g2: one call, one transaction.
    g1b = _group(folder, "g1", ("a", "b", "c"), "Heron", GroupOrigin.USER)
    store.save_groups(folder, [g1b], removed_ids=["g2"])
    assert store.load_groups(folder) == [g1b]
    # replace_all drops everything else of the folder.
    g3 = _group(folder, "g3", ("a",))
    store.save_groups(folder, [g3], replace_all=True)
    assert store.load_groups(folder) == [g3]
    store.close()


def test_members_of_unknown_items_are_skipped(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    store.open(folder)
    store.save_groups(folder, [_group(folder, "g1", ("a", "ghost"))])
    assert store.load_groups(folder)[0].members == ("a",)
    store.close()


def test_descriptors_round_trip(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    store.open(folder)
    d = Descriptor(2**64 - 5, bytes(range(192)), bytes(128))
    store.save_descriptors(folder, [("a", "a.jpg:16:1", d)])
    assert store.load_descriptors(folder) == {"a": ("a.jpg:16:1", d)}
    store.close()


def test_export_log_and_cascade_on_folder_delete(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg"])
    db = tmp_path / "s.sqlite3"
    store = SessionStore(db)
    store.open(folder)
    store.save_groups(folder, [_group(folder, "g1", ("a", "b"))])
    store.save_descriptors(folder, [("a", "sig", Descriptor(1, bytes(192), bytes(128)))])
    store.append_export_log(folder, [("a", "/out/G/a.jpg", "G", Mark.KEEP, 3)])
    assert store.export_log(folder)[0][:2] == ("a", "/out/G/a.jpg")
    with store._tx() as c:  # noqa: SLF001 - simulate removing the folder's session
        c.execute("DELETE FROM folder_session WHERE folder_path=?", (SessionStore.key(folder),))
    store.close()
    conn = sqlite3.connect(db)
    for table in ("photo_group", "group_member", "item_descriptor", "export_log", "item"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table  # noqa: S608
    conn.close()


def test_deleting_an_item_drops_its_membership_and_empty_groups(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    store.open(folder)
    store.save_groups(folder, [_group(folder, "g1", ("a",)), _group(folder, "g2", ("b",))])
    with store._tx() as c:  # noqa: SLF001
        c.execute("DELETE FROM item WHERE base_key='b'")
    assert [g.id for g in store.load_groups(folder)] == ["g1"]
    store.close()
