"""Decision history (T034): FR-015, data-model.md DecisionChange."""

from __future__ import annotations

from pathlib import Path

from laica.core.history import DecisionHistory, mark_change, rating_change
from laica.core.models import HISTORY_CAP, DecisionChange, DecisionKind, Mark, RestoreDecision
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import touch_files


def _setup(store: SessionStore, folder: Path, n: int = 3):
    touch_files(folder, [f"IMG_{i}.JPG" for i in range(n)])
    session = store.open(folder, scan_folder(folder))
    return session, DecisionHistory(store, session)


def test_apply_undo_redo_single(store: SessionStore, photo_dir: Path) -> None:
    session, h = _setup(store, photo_dir)
    h.apply(mark_change(session, ["img_0"], Mark.KEEP))
    assert session.item("img_0").mark is Mark.KEEP
    assert store.stored_marks(photo_dir)["img_0"] == (Mark.KEEP, 0)
    assert h.can_undo and not h.can_redo
    h.undo()
    assert session.item("img_0").mark is Mark.NONE
    assert store.stored_marks(photo_dir)["img_0"] == (Mark.NONE, 0)
    h.redo()
    assert session.item("img_0").mark is Mark.KEEP


def test_multi_item_change_is_one_step(store: SessionStore, photo_dir: Path) -> None:
    session, h = _setup(store, photo_dir)
    h.apply(mark_change(session, ["img_0"], Mark.KEEP))
    h.apply(mark_change(session, ["img_0", "img_1", "img_2"], Mark.REJECT))
    assert {it.mark for it in session.items} == {Mark.REJECT}
    h.undo()
    assert [session.item(k).mark for k in ("img_0", "img_1", "img_2")] == [Mark.KEEP, Mark.NONE, Mark.NONE]


def test_new_change_clears_redo(store: SessionStore, photo_dir: Path) -> None:
    session, h = _setup(store, photo_dir)
    h.apply(mark_change(session, ["img_0"], Mark.KEEP))
    h.undo()
    h.apply(rating_change(session, ["img_1"], 3))
    assert not h.can_redo
    assert session.item("img_1").rating == 3


def test_cap(store: SessionStore, photo_dir: Path) -> None:
    session, h = _setup(store, photo_dir, n=1)
    for i in range(HISTORY_CAP + 50):
        h.apply(rating_change(session, ["img_0"], (i % 5) + 1))
    undone = 0
    while h.undo() is not None:
        undone += 1
    assert undone == HISTORY_CAP


def test_restore_change_round_trip(store: SessionStore, photo_dir: Path) -> None:
    session, h = _setup(store, photo_dir, n=2)
    change = DecisionChange(
        item_keys=("img_0", "img_1"),
        kind=DecisionKind.RESTORE,
        before={"img_0": (Mark.NONE, 0), "img_1": (Mark.NONE, 0)},
        after={"img_0": (Mark.KEEP, 4), "img_1": (Mark.REJECT, 0)},
    )
    h.apply(change)
    store.set_restore_decision(photo_dir, RestoreDecision.RESTORED)
    session.restore_decision = RestoreDecision.RESTORED
    assert (session.item("img_0").mark, session.item("img_0").rating) == (Mark.KEEP, 4)
    h.undo()
    assert (session.item("img_0").mark, session.item("img_0").rating) == (Mark.NONE, 0)
    assert session.restore_decision is RestoreDecision.NONE
    reopened = store.open(photo_dir, scan_folder(photo_dir))
    assert reopened.restore_decision is RestoreDecision.NONE
    h.redo()
    assert session.restore_decision is RestoreDecision.RESTORED


def test_record_does_not_reapply(store: SessionStore, photo_dir: Path) -> None:
    session, h = _setup(store, photo_dir, n=1)
    change = mark_change(session, ["img_0"], Mark.KEEP)
    h.record(change)  # e.g. a change the store already wrote
    assert h.can_undo
    h.undo()
    assert session.item("img_0").mark is Mark.NONE
