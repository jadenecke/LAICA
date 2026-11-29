"""apply_finalize_result (T052): data-model.md "Applying the result to the session"."""

from __future__ import annotations

import os
from pathlib import Path

from laica.core.finalize import RemovalConfirmation, execute, plan_removal
from laica.core.models import Mark, PairType
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import touch_files


class _DeletingTrash:
    """Actually removes files (in a temp dir) so the store can be checked against disk."""

    def __init__(self, fail: set[str] | None = None) -> None:
        self.fail = fail or set()

    def trash(self, path: Path) -> None:
        if path.name in self.fail:
            raise PermissionError("locked")
        os.remove(path)

    def delete_permanently(self, path: Path) -> None:
        os.remove(path)


def test_result_applied_to_store(store: SessionStore, photo_dir: Path) -> None:
    touch_files(photo_dir, ["FULL.JPG", "FULL.CR3", "PART.JPG", "PART.CR3", "FAIL.JPG", "KEEP.JPG"])
    session = store.open(photo_dir, scan_folder(photo_dir))
    store.set_mark(photo_dir, ["full", "part", "fail"], Mark.REJECT)
    store.set_rating(photo_dir, ["part"], 3)
    session = store.open(photo_dir, scan_folder(photo_dir))
    plan = plan_removal(session, frozenset({"PART.CR3"}))
    result = execute(plan, RemovalConfirmation.from_user(plan), _DeletingTrash(fail={"FAIL.JPG"}), lambda _p: False)
    store.apply_finalize_result(photo_dir, result, plan)

    marks = store.stored_marks(photo_dir)
    assert "full" not in marks  # fully removed: dropped
    assert marks["part"] == (Mark.NONE, 3)  # partial: unmarked, rating kept
    assert marks["fail"] == (Mark.REJECT, 0)  # failed: stays rejected for a retry
    assert marks["keep"] == (Mark.NONE, 0)

    reopened = store.open(photo_dir, scan_folder(photo_dir))
    part = reopened.item("part")
    assert part.pair_type is PairType.RAW_ONLY
    assert [f.name for f in part.files] == ["PART.CR3"]
    assert not any(it.missing for it in reopened.items)
