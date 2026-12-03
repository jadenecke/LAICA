"""Catalog schema v3 (feature 004, T007): upgrade from v2, shots, stacks, dismissed sets and
panorama pairs round-trip; cached shots are dropped when a file or the reader changes.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from laica.core import makernotes
from laica.core.models import (
    Drive,
    Group,
    GroupOrigin,
    ItemMetadata,
    Mark,
    PanoPair,
    ShotInfo,
    Stack,
    StackKind,
    StackOrigin,
)
from laica.core.session_store import SCHEMA_V1, SCHEMA_VERSION, SessionStore
from tests.helpers.files import touch_files

V3_TABLES = {"item_shot", "stack", "stack_member", "stack_dismissed", "pano_pair"}


def _tables(db: Path) -> set[str]:
    conn = sqlite3.connect(db)
    try:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()


def _v2_catalog(db: Path, folder: Path) -> None:
    """A catalog as feature 003 wrote it: decided items and a user group."""
    from laica.core import session_store

    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA_V1 + session_store._SCHEMA_V2)  # noqa: SLF001
    key = SessionStore.key(folder)
    now = "2026-01-01T00:00:00+00:00"
    conn.execute("INSERT INTO folder_session(folder_path, opened_at, updated_at) VALUES (?,?,?)", (key, now, now))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)", (key, "a", "KEEP", 4))
    conn.execute("INSERT INTO item(folder_path, base_key, mark, rating) VALUES (?,?,?,?)", (key, "b", "REJECT", 0))
    conn.execute("INSERT INTO photo_group VALUES (?,?,?,?,?,?,?)", ("g1", key, "Heron", "USER", None, now, now))
    conn.execute("INSERT INTO group_member VALUES (?,?,?,?)", (key, "a", "g1", 0))
    conn.execute("INSERT INTO group_member VALUES (?,?,?,?)", (key, "b", "g1", 1))
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()


def test_v2_catalog_is_upgraded_in_place(tmp_path: Path) -> None:
    db, folder = tmp_path / "s.sqlite3", tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg"])
    _v2_catalog(db, folder)
    store = SessionStore(db)
    assert not store.read_only
    assert store.stored_marks(folder) == {"a": (Mark.KEEP, 4), "b": (Mark.REJECT, 0)}
    assert [g.members for g in store.load_groups(folder)] == [("a", "b")]
    assert store.load_stacks(folder) == [] and store.dismissed_sets(folder) == set()
    store.close()
    assert SCHEMA_VERSION >= 3
    assert _tables(db) >= V3_TABLES
    conn = sqlite3.connect(db)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    conn.close()


def test_newer_catalog_opens_read_only(tmp_path: Path) -> None:
    db = tmp_path / "s.sqlite3"
    SessionStore(db).close()
    conn = sqlite3.connect(db)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.commit()
    conn.close()
    store = SessionStore(db)
    assert store.read_only
    store.close()


def _meta(it_sig: str, **kw: object) -> ItemMetadata:
    shot = ShotInfo(make="FUJIFILM", drive=Drive.BRACKET, sequence=1, signature=it_sig,
                    reader_version=makernotes.READER_VERSION, **kw)  # type: ignore[arg-type]
    return ItemMetadata(capture_time=datetime(2026, 11, 30, 22, 58), is_fallback=False, shot=shot)


def test_shots_round_trip_and_are_invalidated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg"])
    db = tmp_path / "s.sqlite3"
    store = SessionStore(db)
    session = store.open(folder)
    items = session.item_map()
    rows = [(k, _meta(it.signature, iso=2500 + i), None, None) for i, (k, it) in enumerate(sorted(items.items()))]
    store.save_metadata_many(folder, rows)
    again = store.open(folder).item_map()
    assert again["a"].shot == rows[0][1].shot and again["b"].shot == rows[1][1].shot
    # A changed file drops its cached shot (and its metadata); the other stays.
    p = folder / "b.jpg"
    p.write_bytes(b"changed")
    os.utime(p, ns=(1, 1))
    third = store.open(folder).item_map()
    assert third["a"].shot is not None and third["b"].shot is None
    # A newer reader version drops every cached shot.
    monkeypatch.setattr(makernotes, "READER_VERSION", makernotes.READER_VERSION + 1)
    assert all(it.shot is None for it in store.open(folder).items)
    store.close()


def _stack(folder: Path, sid: str, members: tuple[str, ...], origin: StackOrigin = StackOrigin.CAMERA,
           kind: StackKind = StackKind.EXPOSURE_BRACKET, cover: str | None = None) -> Stack:
    return Stack(sid, SessionStore.key(folder), kind, members, cover or members[0], origin)


def test_stacks_round_trip_replace_and_cascade(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg", "c.jpg", "d.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    store.open(folder)
    s1 = _stack(folder, "s1", ("c", "a", "b"), cover="a")  # shooting order is kept as given
    store.save_stacks(folder, [s1])
    assert store.load_stacks(folder) == [s1]
    s1b = _stack(folder, "s1", ("a", "b"), StackOrigin.CONFIRMED, cover="b")
    s3 = _stack(folder, "s3", ("c", "d"), StackOrigin.SUGGESTED, StackKind.PANORAMA)
    store.save_stacks(folder, [s1b, s3])
    assert sorted(store.load_stacks(folder), key=lambda s: s.id) == [s1b, s3]
    store.save_stacks(folder, [], removed_ids=["s3"])
    assert store.load_stacks(folder) == [s1b]
    store.save_stacks(folder, [s3], replace_all=True)
    assert store.load_stacks(folder) == [s3]
    # Deleting an item leaves a one-frame stack, which is not loaded.
    with store._tx() as c:  # noqa: SLF001
        c.execute("DELETE FROM item WHERE base_key='d'")
    assert store.load_stacks(folder) == []
    store.close()


def test_dismissed_sets_and_pano_pairs(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg", "c.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    store.open(folder)
    store.dismiss_stacks(folder, [("b", "a"), ("c", "b")])
    assert store.dismissed_sets(folder) == {frozenset({"a", "b"}), frozenset({"b", "c"})}
    pairs = [PanoPair("a", "b", "a.jpg:1:1", "b.jpg:1:1", 0.3, -0.01, 0.4),
             PanoPair("b", "c", "b.jpg:1:1", "c.jpg:1:1", 0.0, 0.0, 0.9)]
    store.save_pano_pairs(folder, pairs)
    assert store.load_pano_pairs(folder) == {("a", "b"): pairs[0], ("b", "c"): pairs[1]}
    store.close()


def test_groups_still_work_next_to_stacks(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    store.open(folder)
    g = Group("g1", SessionStore.key(folder), None, GroupOrigin.SUGGESTED, ("a", "b"), date(2026, 1, 1))
    store.save_groups(folder, [g])
    store.save_stacks(folder, [_stack(folder, "s1", ("a", "b"))])
    assert store.load_groups(folder) == [g] and len(store.load_stacks(folder)) == 1
    store.close()
