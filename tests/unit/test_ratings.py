"""Ratings (T073): FR-012, data-model.md Item.rating."""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.core.history import DecisionHistory, mark_change, rating_change
from laica.core.models import Mark
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import touch_files


def test_rating_persists(store: SessionStore, photo_dir: Path) -> None:
    touch_files(photo_dir, ["A.JPG", "B.JPG"])
    store.open(photo_dir, scan_folder(photo_dir))
    store.set_rating(photo_dir, ["a"], 4)
    reopened = store.open(photo_dir, scan_folder(photo_dir))
    assert reopened.item("a").rating == 4 and reopened.item("b").rating == 0


@pytest.mark.parametrize("bad", [-1, 6, 2.5, "3", True])
def test_out_of_range_rejected(store: SessionStore, photo_dir: Path, bad: object) -> None:
    touch_files(photo_dir, ["A.JPG"])
    session = store.open(photo_dir, scan_folder(photo_dir))
    with pytest.raises(ValueError):
        store.set_rating(photo_dir, ["a"], bad)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        rating_change(session, ["a"], bad)  # type: ignore[arg-type]


def test_mark_and_rating_are_independent(store: SessionStore, photo_dir: Path) -> None:
    touch_files(photo_dir, ["A.JPG"])
    session = store.open(photo_dir, scan_folder(photo_dir))
    h = DecisionHistory(store, session)
    h.apply(rating_change(session, ["a"], 5))
    h.apply(mark_change(session, ["a"], Mark.KEEP))
    assert (session.item("a").mark, session.item("a").rating) == (Mark.KEEP, 5)
    h.apply(mark_change(session, ["a"], Mark.REJECT))
    assert session.item("a").rating == 5
    h.apply(rating_change(session, ["a"], 0))
    assert session.item("a").mark is Mark.REJECT
    assert store.stored_marks(photo_dir)["a"] == (Mark.REJECT, 0)


def test_rating_is_undoable(store: SessionStore, photo_dir: Path) -> None:
    touch_files(photo_dir, ["A.JPG"])
    session = store.open(photo_dir, scan_folder(photo_dir))
    h = DecisionHistory(store, session)
    h.apply(rating_change(session, ["a"], 3))
    h.apply(rating_change(session, ["a"], 1))
    h.undo()
    assert session.item("a").rating == 3
    assert store.stored_marks(photo_dir)["a"] == (Mark.NONE, 3)
