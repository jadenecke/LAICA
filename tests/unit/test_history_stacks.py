"""Stack edits and undo (feature 004 US2, T028; data-model.md transitions)."""

from __future__ import annotations

from pathlib import Path

from laica.core import stacks
from laica.core.history import DecisionHistory, mark_change
from laica.core.models import Mark, Stack, StackChange, StackKind, StackOrigin
from laica.core.session_store import SessionStore
from tests.helpers.files import touch_files

F = "/photos"


def st(sid: str, members: tuple[str, ...], origin: StackOrigin = StackOrigin.CAMERA,
       kind: StackKind = StackKind.FOCUS_BRACKET, cover: str | None = None) -> Stack:
    return Stack(sid, F, kind, members, cover or members[0], origin)


def test_confirm() -> None:
    s = st("s", ("a", "b", "c"), StackOrigin.SUGGESTED, StackKind.PANORAMA)
    ch = stacks.confirm(s)
    assert ch.before == (s,) and ch.after[0].origin is StackOrigin.CONFIRMED and ch.label == "Confirm stack"


def test_create_from_singles_and_merge_stacks() -> None:
    order = ["a", "b", "c", "d", "e"]
    ch = stacks.create(["c", "a"], [], order, folder=F)
    (new,) = ch.after
    assert new.members == ("a", "c") and new.origin is StackOrigin.USER and new.kind is StackKind.MIXED
    assert ch.before == () and ch.label == "Make stack"
    s1 = st("s1", ("a", "b"), kind=StackKind.ISO_BRACKET)
    s2 = st("s2", ("d", "e"), kind=StackKind.ISO_BRACKET)
    merged = stacks.create(["b", "d", "c"], [s1, s2], order, folder=F)
    (m,) = merged.after
    assert m.members == ("a", "b", "c", "d", "e") and m.kind is StackKind.ISO_BRACKET
    assert set(merged.before) == {s1, s2} and m.cover == s1.cover


def test_remove_frames() -> None:
    s = st("s", ("a", "b", "c"))
    ch = stacks.remove(s, ["b"])
    assert ch.after[0].members == ("a", "c") and ch.after[0].origin is StackOrigin.USER
    assert ch.label == "Take out of stack"
    gone = stacks.remove(s, ["a", "b"])  # one frame left: the stack is dissolved
    assert gone.after == () and gone.dismissed == (("a", "b", "c"),)


def test_remove_the_cover_moves_it() -> None:
    s = st("s", ("a", "b", "c"), cover="b")
    assert stacks.remove(s, ["b"]).after[0].cover in ("a", "c")


def test_dissolve_and_set_cover() -> None:
    s = st("s", ("a", "b", "c"), StackOrigin.SUGGESTED, StackKind.PANORAMA)
    ch = stacks.dissolve(s)
    assert ch.after == () and ch.dismissed == (("a", "b", "c"),) and ch.label == "Dissolve stack"
    cov = stacks.set_cover(st("t", ("a", "b")), "b")
    assert cov.after[0].cover == "b" and cov.after[0].origin is StackOrigin.USER and cov.label == "Set cover"
    confirmed = stacks.set_cover(st("t", ("a", "b"), StackOrigin.CONFIRMED), "b")
    assert confirmed.after[0].origin is StackOrigin.CONFIRMED


def _history(tmp_path: Path) -> tuple[SessionStore, DecisionHistory, list[tuple[StackChange, tuple[Stack, ...]]]]:
    folder = tmp_path / "photos"
    touch_files(folder, ["a.jpg", "b.jpg", "c.jpg"])
    store = SessionStore(tmp_path / "s.sqlite3")
    session = store.open(folder)
    h = DecisionHistory(store, session)
    seen: list[tuple[StackChange, tuple[Stack, ...]]] = []
    h.on_stack_change = lambda ch, now, _removed: seen.append((ch, now))
    return store, h, seen


def test_stack_changes_share_the_history_with_decisions(tmp_path: Path) -> None:
    store, h, seen = _history(tmp_path)
    folder = h.session.folder_path
    key = SessionStore.key(folder)
    s = Stack("s", key, StackKind.PANORAMA, ("a", "b", "c"), "b", StackOrigin.SUGGESTED)
    store.save_stacks(folder, [s])
    h.apply_stacks(stacks.dissolve(s))
    assert store.load_stacks(folder) == [] and store.dismissed_sets(folder) == {frozenset("abc")}
    # A decision on a closed stack is one change for all its frames.
    h.apply(mark_change(h.session, ["a", "b", "c"], Mark.KEEP))
    assert [it.mark for it in h.session.items] == [Mark.KEEP] * 3
    h.undo()
    assert [it.mark for it in h.session.items] == [Mark.NONE] * 3
    h.undo()  # the dissolve
    assert store.load_stacks(folder) == [s] and store.dismissed_sets(folder) == set()
    assert seen[-1][1] == (s,)
    h.redo()
    assert store.load_stacks(folder) == []
    store.close()
