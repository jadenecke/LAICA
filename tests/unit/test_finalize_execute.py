"""execute (T051): FR-025–FR-027, data-model.md RemovalResult; uses RecordingTrash."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from laica.core.finalize import (
    ConfirmationMismatchError,
    RemovalConfirmation,
    execute,
    plan_removal,
)
from laica.core.models import FailureReason, Mark
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import touch_files
from tests.helpers.trash import RecordingTrash


def _plan(store: SessionStore, folder: Path, names: list[str], rejects: list[str], unticked=frozenset()):
    touch_files(folder, names, size=50)
    session = store.open(folder, scan_folder(folder))
    for it in session.items:
        if it.base_key in rejects:
            it.mark = Mark.REJECT
    return plan_removal(session, frozenset(unticked))


def _never(_paths: list[Path]) -> bool:
    raise AssertionError("must not ask")


def test_confirmation_must_match_plan(store: SessionStore, photo_dir: Path) -> None:
    plan = _plan(store, photo_dir, ["A.JPG"], ["a"])
    other = plan_removal(store.open(photo_dir, scan_folder(photo_dir)))
    with pytest.raises(ConfirmationMismatchError):
        execute(plan, RemovalConfirmation.from_user(other), RecordingTrash(), _never)


def test_confirmation_cannot_be_forged(store: SessionStore, photo_dir: Path) -> None:
    plan = _plan(store, photo_dir, ["A.JPG"], ["a"])
    with pytest.raises(TypeError):
        RemovalConfirmation(plan.id)  # type: ignore[call-arg]


def test_only_ticked_files_are_trashed(store: SessionStore, photo_dir: Path) -> None:
    plan = _plan(store, photo_dir, ["A.JPG", "A.CR3", "A.CR3.xmp", "B.JPG", "C.JPG"], ["a", "b"],
                 unticked={"A.CR3"})
    trash = RecordingTrash()
    result = execute(plan, RemovalConfirmation.from_user(plan), trash, _never)
    assert sorted(p.name for p in trash.trashed) == ["A.JPG", "B.JPG"]
    assert sorted(p.name for p in result.trashed) == ["A.JPG", "B.JPG"]
    assert result.failed == [] and result.deleted_permanently == []


def test_changed_and_missing_files_are_reported(store: SessionStore, photo_dir: Path) -> None:
    plan = _plan(store, photo_dir, ["A.JPG", "B.JPG", "C.JPG"], ["a", "b", "c"])
    (photo_dir / "A.JPG").write_bytes(b"changed content, different size")
    os.remove(photo_dir / "B.JPG")
    trash = RecordingTrash()
    result = execute(plan, RemovalConfirmation.from_user(plan), trash, _never)
    reasons = {p.name: r for p, r in result.failed}
    assert reasons == {"A.JPG": FailureReason.CHANGED_SINCE_PLAN, "B.JPG": FailureReason.MISSING}
    assert [p.name for p in trash.trashed] == ["C.JPG"]


def test_trash_unavailable_asks_once_and_deletes_on_yes(store: SessionStore, photo_dir: Path) -> None:
    plan = _plan(store, photo_dir, ["A.JPG", "B.JPG", "C.JPG"], ["a", "b", "c"])
    trash = RecordingTrash(unavailable={"A.JPG", "B.JPG"})
    asked: list[list[str]] = []

    def ask(paths: list[Path]) -> bool:
        asked.append(sorted(p.name for p in paths))
        return True

    result = execute(plan, RemovalConfirmation.from_user(plan), trash, ask)
    assert asked == [["A.JPG", "B.JPG"]]
    assert sorted(p.name for p in trash.deleted) == ["A.JPG", "B.JPG"]
    assert [p.name for p in result.trashed] == ["C.JPG"]
    assert sorted(p.name for p in result.deleted_permanently) == ["A.JPG", "B.JPG"]


def test_trash_unavailable_declined(store: SessionStore, photo_dir: Path) -> None:
    plan = _plan(store, photo_dir, ["A.JPG"], ["a"])
    trash = RecordingTrash(unavailable={"A.JPG"})
    result = execute(plan, RemovalConfirmation.from_user(plan), trash, lambda _p: False)
    assert trash.deleted == []
    assert [(p.name, r) for p, r in result.failed] == [("A.JPG", FailureReason.NO_TRASH_DECLINED)]


def test_continues_after_failure(store: SessionStore, photo_dir: Path) -> None:
    plan = _plan(store, photo_dir, ["A.JPG", "B.JPG"], ["a", "b"])
    trash = RecordingTrash(fail={"A.JPG": PermissionError("denied")})
    result = execute(plan, RemovalConfirmation.from_user(plan), trash, _never)
    assert [(p.name, r) for p, r in result.failed] == [("A.JPG", FailureReason.PERMISSION_DENIED)]
    assert [p.name for p in result.trashed] == ["B.JPG"]


def test_unrelated_files_never_touched(store: SessionStore, photo_dir: Path) -> None:
    plan = _plan(store, photo_dir, ["A.JPG", "notes.txt", "K.JPG"], ["a"])
    trash = RecordingTrash()
    execute(plan, RemovalConfirmation.from_user(plan), trash, _never)
    assert [p.name for p in trash.trashed] == ["A.JPG"]


def test_files_in_subfolders_are_trashed_where_they_are(store: SessionStore, tmp_path: Path) -> None:
    """Feature 012: relative names; the files go to the Trash from their own folder."""
    from tests.helpers.trees import Shot, make_tree

    root = make_tree(tmp_path / "tree", [Shot("IMG_1"), Shot("A/IMG_1", raw=True), Shot("A/B/IMG_2")])
    session = store.open(root, scan_folder(root))
    for it in session.items:
        it.mark = Mark.REJECT if it.base_key in ("a/img_1", "a/b/img_2") else Mark.KEEP
    plan = plan_removal(session, frozenset({"A/IMG_1.DNG"}))
    trash = RecordingTrash()
    result = execute(plan, RemovalConfirmation.from_user(plan), trash, _never)
    root = root.resolve()
    assert sorted(trash.trashed) == sorted([root / "A" / "IMG_1.JPG", root / "A" / "B" / "IMG_2.JPG"])
    assert result.failed == []
