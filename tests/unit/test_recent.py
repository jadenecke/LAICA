"""Recent-folder list (US5, research H9, data-model.md RecentFolders; T044)."""

from __future__ import annotations

from datetime import datetime

from laica.core.recent import MAX_RECENT, RecentFolder, add, parse, remove, serialise

T = datetime(2026, 11, 30, 12, 0, 0)


def _key(p: str) -> str:
    return p.rstrip("/").lower()


def test_add_puts_newest_first_and_moves_existing() -> None:
    lst = add([], "/a", T, _key)
    lst = add(lst, "/b", T, _key)
    assert [e.path for e in lst] == ["/b", "/a"]
    lst = add(lst, "/A/", T, _key)  # same folder by key: moves to the top, new spelling kept
    assert [e.path for e in lst] == ["/A/", "/b"]


def test_capped() -> None:
    lst: list[RecentFolder] = []
    for i in range(MAX_RECENT + 5):
        lst = add(lst, f"/f{i}", T, _key)
    assert len(lst) == MAX_RECENT == 10
    assert lst[0].path == "/f14"


def test_round_trip_and_invalid_input() -> None:
    lst = add(add([], "/a", T, _key), "/b", T, _key)
    assert parse(serialise(lst)) == lst
    assert parse(None) == []
    assert parse("not json") == []
    assert parse('{"path": "/x"}') == []
    assert parse('[{"path": "/x", "opened": "2026-01-01T00:00:00"}, {"nope": 1}, 3]') == [
        RecentFolder("/x", "2026-01-01T00:00:00")
    ]


def test_remove() -> None:
    lst = add(add([], "/a", T, _key), "/b", T, _key)
    assert [e.path for e in remove(lst, "/A", _key)] == ["/b"]
