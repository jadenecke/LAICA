"""Finish: export + Trash under one confirmation (feature 009, T006, research R1/R3/R4)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from laica.core.finish import (
    ConfirmationMismatchError,
    FinishConfirmation,
    FinishScope,
    UndecidedPhotosError,
    execute,
    plan_finish,
)
from laica.core.grouping import Grouping
from laica.core.models import FolderSession, Group, GroupOrigin, Mark, Stack, StackKind, StackOrigin
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import touch_files
from tests.helpers.trash import RecordingTrash

D = date(2026, 6, 1)


def _group(gid: str, keys: tuple[str, ...], name: str) -> Group:
    return Group(gid, "/f", name, GroupOrigin.USER, keys, D)


@pytest.fixture
def shoot(store: SessionStore, tmp_path: Path) -> tuple[FolderSession, Grouping]:
    """Heron (a, b, c), Duck (d, e); a is JPG+CR3. Kept a, d; rejected b, e; c unmarked."""
    folder = tmp_path / "shoot"
    touch_files(folder, ["a.JPG", "a.CR3", "b.JPG", "c.JPG", "d.JPG", "e.JPG"], size=64)
    session = store.open(folder, scan_folder(folder))
    grouping = Grouping([_group("g1", ("a", "b", "c"), "Heron"), _group("g2", ("d", "e"), "Duck")],
                        session.items)
    marks = {"a": Mark.KEEP, "d": Mark.KEEP, "b": Mark.REJECT, "e": Mark.REJECT}
    for it in session.items:
        it.mark = marks.get(it.base_key, Mark.NONE)
    return session, grouping


def _run(plan, trash=None, **kw):  # noqa: ANN001, ANN202
    trash = trash or RecordingTrash()
    return execute(plan, FinishConfirmation.from_user(plan), trash, on_trash_unavailable=lambda _p: False, **kw), trash


def test_whole_folder_exports_kept_trashes_rejected_leaves_unmarked(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    out = tmp_path / "out"
    plan = plan_finish(session, grouping, FinishScope.whole(session), out)
    assert (plan.export_count, plan.trash_count, plan.unmarked_keys) == (2, 2, ("c",))
    progress: list[tuple[int, int]] = []
    result, trash = _run(plan, progress=lambda d, t: progress.append((d, t)))
    assert sorted(p.name for p in out.rglob("*") if p.is_file()) == ["a.CR3", "a.JPG", "d.JPG"]
    assert sorted(p.name for p in trash.trashed) == ["b.JPG", "e.JPG"]
    assert (session.folder_path / "c.JPG").exists()
    assert result.export is not None and result.removal is not None and not result.cancelled
    assert progress[-1] == (4, 4)  # 2 photos exported + 2 files trashed


def test_parts_switched_off_are_none_and_not_run(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_finish(session, grouping, FinishScope.whole(session), tmp_path / "out", trash_on=False)
    assert plan.removal is None and plan.export is not None
    result, trash = _run(plan)
    assert trash.trashed == [] and result.removal is None
    plan = plan_finish(session, grouping, FinishScope.whole(session), None, export_on=False)
    assert plan.export is None and plan.removal is not None


def test_empty_plan(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_finish(session, grouping, FinishScope.whole(session), tmp_path / "out", export_on=False,
                       trash_on=False)
    assert plan.is_empty
    result, trash = _run(plan)
    assert result.export is None and result.removal is None and trash.trashed == []


def test_wrong_confirmation_is_refused(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_finish(session, grouping, FinishScope.whole(session), tmp_path / "out")
    other = plan_finish(session, grouping, FinishScope.whole(session), tmp_path / "out")
    with pytest.raises(ConfirmationMismatchError):
        execute(plan, FinishConfirmation.from_user(other), RecordingTrash(), on_trash_unavailable=lambda _p: False)
    with pytest.raises(TypeError):
        FinishConfirmation(plan.id, object())


def test_cancel_during_export_skips_the_trash_part(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_finish(session, grouping, FinishScope.whole(session), tmp_path / "out")
    result, trash = _run(plan, cancelled=lambda: True)
    assert result.cancelled and result.removal is None and trash.trashed == []
    assert (session.folder_path / "b.JPG").exists()


def test_failed_export_photo_does_not_stop_the_trash_part(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_finish(session, grouping, FinishScope.whole(session), tmp_path / "out")
    (session.folder_path / "d.JPG").write_bytes(b"changed since the overview")
    result, trash = _run(plan)
    assert result.export is not None and len(result.export.moved_keys) == 1
    assert sorted(p.name for p in trash.trashed) == ["b.JPG", "e.JPG"]


def test_group_scope(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    with pytest.raises(UndecidedPhotosError) as err:
        plan_finish(session, grouping, FinishScope.group(session, grouping, "g1"), tmp_path / "out")
    assert (err.value.count, err.value.first_key) == (1, "c")
    plan = plan_finish(session, grouping, FinishScope.group(session, grouping, "g2"), tmp_path / "out")
    assert plan.export is not None and [e.item_key for _f, e in plan.export.entries] == ["d"]
    assert plan.removal is not None and [e.item_key for e in plan.removal.entries] == ["e"]
    assert plan.unmarked_keys == ()


def test_group_scope_includes_closed_stack_frames(shoot) -> None:  # noqa: ANN001
    session, grouping = shoot
    st = Stack("s1", "/f", StackKind.EXPOSURE_BRACKET, ("d", "c"), "d", StackOrigin.SUGGESTED)
    scope = FinishScope.group(session, grouping, "g2", closed_stacks=[st])
    assert scope.keys == {"c", "d", "e"}
