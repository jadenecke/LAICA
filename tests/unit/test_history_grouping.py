"""Grouping changes share the undo history with decisions (feature 003, T005, research G6)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from laica.core import history as history_mod
from laica.core.history import DecisionHistory, mark_change
from laica.core.models import Group, GroupingChange, GroupOrigin, Mark
from laica.core.session_store import SessionStore
from tests.helpers.files import touch_files


@pytest.fixture
def setup(tmp_path: Path):  # noqa: ANN201
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg", "c.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    session = store.open(folder)
    yield store, session, folder
    store.close()


def _g(folder: Path, gid: str, members: tuple[str, ...], origin: GroupOrigin = GroupOrigin.SUGGESTED,
       name: str | None = None) -> Group:
    return Group(gid, SessionStore.key(folder), name, origin, members, date(2026, 6, 1))


def test_grouping_change_undo_redo_writes_through(setup) -> None:  # noqa: ANN001
    store, session, folder = setup
    g1, g2 = _g(folder, "g1", ("a", "b")), _g(folder, "g2", ("c",))
    store.save_groups(folder, [g1, g2])
    merged = _g(folder, "g1", ("a", "b", "c"), GroupOrigin.USER)
    change = GroupingChange(before=(g1, g2), after=(merged,), label="Merge groups")
    h = DecisionHistory(store, session)
    seen: list[tuple[GroupingChange, tuple[Group, ...], tuple[str, ...]]] = []
    h.on_grouping_change = lambda c, groups, removed: seen.append((c, groups, removed))
    h.apply_grouping(change)
    assert store.load_groups(folder) == [merged]
    assert seen[-1][1:] == ((merged,), ("g2",))
    assert h.undo() is change
    assert sorted(store.load_groups(folder), key=lambda g: g.id) == [g1, g2]
    assert seen[-1][1:] == ((g1, g2), ())
    assert h.redo() is change
    assert store.load_groups(folder) == [merged]
    assert seen[-1][2] == ("g2",)


def test_decisions_and_grouping_undo_in_user_order(setup) -> None:  # noqa: ANN001
    store, session, folder = setup
    g1 = _g(folder, "g1", ("a", "b", "c"))
    store.save_groups(folder, [g1])
    h = DecisionHistory(store, session)
    h.apply(mark_change(session, ["a"], Mark.KEEP))
    split = GroupingChange((g1,), (_g(folder, "g1", ("a",), GroupOrigin.USER),
                                   _g(folder, "g9", ("b", "c"), GroupOrigin.USER)), "Split group")
    h.apply_grouping(split)
    h.apply(mark_change(session, ["b"], Mark.REJECT))
    assert h.undo() is not split  # the reject first
    assert store.stored_marks(folder)["b"][0] is Mark.NONE
    assert h.undo() is split
    assert store.load_groups(folder) == [g1]
    assert h.undo() is not None  # then the keep
    assert store.stored_marks(folder)["a"][0] is Mark.NONE
    assert not h.can_undo


def test_new_decision_clears_redo_of_grouping(setup) -> None:  # noqa: ANN001
    store, session, folder = setup
    g1 = _g(folder, "g1", ("a",))
    store.save_groups(folder, [g1])
    h = DecisionHistory(store, session)
    h.apply_grouping(GroupingChange((g1,), (_g(folder, "g1", ("a",), GroupOrigin.USER, "Heron"),),
                                    "Rename group"))
    h.undo()
    assert h.can_redo
    h.apply(mark_change(session, ["a"], Mark.KEEP))
    assert not h.can_redo


def test_cap_applies_to_both_kinds(setup, monkeypatch) -> None:  # noqa: ANN001
    store, session, folder = setup
    monkeypatch.setattr(history_mod, "HISTORY_CAP", 3)
    g1 = _g(folder, "g1", ("a",))
    store.save_groups(folder, [g1])
    h = DecisionHistory(store, session)
    for i in range(3):
        h.apply_grouping(GroupingChange((g1,), (g1,), f"noop {i}"))
    h.apply(mark_change(session, ["a"], Mark.KEEP))
    undone = 0
    while h.undo() is not None:
        undone += 1
    assert undone == 3
