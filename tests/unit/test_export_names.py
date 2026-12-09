"""Export names with the date + number prefix (feature 009, T022, contracts/export-names.md)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from laica.core.export import ExportConfirmation, execute, highest_number, plan_export, prefixed
from laica.core.grouping import Grouping
from laica.core.models import FolderSession, Group, GroupOrigin, Mark
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import hash_tree, touch_files

D = date(2026, 6, 1)


@pytest.fixture
def shoot(store: SessionStore, tmp_path: Path) -> tuple[FolderSession, Grouping]:
    """Kept a (JPG+RAF+xmp, 2 June 09:00), b (1 June 18:00), c (2 June 08:00); one group."""
    folder = tmp_path / "shoot"
    touch_files(folder, ["a.JPG", "a.RAF", "a.RAF.xmp", "b.JPG", "c.JPG"], size=32)
    session = store.open(folder, scan_folder(folder))
    times = {"a": datetime(2026, 6, 2, 9), "b": datetime(2026, 6, 1, 18), "c": datetime(2026, 6, 2, 8)}
    for it in session.items:
        it.mark = Mark.KEEP
        it.capture_time = times[it.base_key]
    grouping = Grouping([Group("g1", "/f", "Day", GroupOrigin.USER, ("b", "c", "a"), D)], session.items)
    return session, grouping


def _names(plan) -> dict[str, tuple[str, ...]]:  # noqa: ANN001
    return {e.item_key: e.target_names for _f, e in plan.entries}


def test_prefixed() -> None:
    assert prefixed("DSCF1234.RAF", date(2026, 6, 1), 1) == "2026-06-01_0001_DSCF1234.RAF"
    assert prefixed("x.JPG", date(2026, 6, 1), 12345) == "2026-06-01_12345_x.JPG"


def test_all_files_of_a_photo_share_one_prefix_and_numbers_run_across_days(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_export(session, grouping, tmp_path / "out", prefix=True)
    names = _names(plan)
    assert names["b"] == ("2026-06-01_0001_b.JPG",)
    assert names["c"] == ("2026-06-02_0002_c.JPG",)  # no restart on a new day (clarification Q1 = C)
    assert names["a"] == ("2026-06-02_0003_a.JPG", "2026-06-02_0003_a.RAF", "2026-06-02_0003_a.RAF.xmp")
    assert (plan.prefix, plan.first_number) == (True, 1)


def test_continues_after_highest_number_in_target_and_subfolders(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    out = tmp_path / "out"
    touch_files(out / "Old group" / "Bracket 10-00-00", ["2026-05-30_0041_x.JPG"])
    touch_files(out / "Singles", ["2026-05-30_0007_y.JPG", "notes.txt"])
    touch_files(out / "a" / "b" / "c", ["2026-05-30_0999_too_deep.JPG"])  # three levels down: ignored
    assert highest_number(out) == 41
    plan = plan_export(session, grouping, out, prefix=True)
    assert plan.first_number == 42
    assert _names(plan)["b"] == ("2026-06-01_0042_b.JPG",)


def test_highest_number_of_a_missing_folder_is_zero(tmp_path: Path) -> None:
    assert highest_number(tmp_path / "nothing") == 0


def test_five_digits_after_9999(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    out = tmp_path / "out"
    touch_files(out, ["2026-05-30_9999_z.JPG"])
    assert _names(plan_export(session, grouping, out, prefix=True))["b"] == ("2026-06-01_10000_b.JPG",)


def test_missing_capture_date_uses_the_file_time(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    for it in session.items:
        if it.base_key == "b":
            it.capture_time = None
    day = datetime.fromtimestamp((session.folder_path / "b.JPG").stat().st_mtime).date()
    name = _names(plan_export(session, grouping, tmp_path / "out", prefix=True))["b"][0]
    assert name.startswith(f"{day:%Y-%m-%d}_")
    assert name.endswith("_b.JPG")


def test_a_numbered_file_in_the_group_folder_never_clashes(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    """Numbering continues after every numbered file, so prefixed names cannot clash."""
    session, grouping = shoot
    out = tmp_path / "out"
    touch_files(out / "Day", ["2026-06-01_0001_b.JPG"])
    plan = plan_export(session, grouping, out, prefix=True)
    assert _names(plan)["b"] == ("2026-06-01_0002_b.JPG",)  # continues; no clash at all


def test_without_prefix_names_are_unchanged(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    names = _names(plan_export(session, grouping, tmp_path / "out"))
    assert names["a"] == ("a.JPG", "a.RAF", "a.RAF.xmp")
    assert all(e.number is None for _f, e in plan_export(session, grouping, tmp_path / "out").entries)


def test_execute_moves_with_prefixed_names_and_never_renames_in_the_source(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    for it in session.items:
        if it.base_key == "c":
            it.mark = Mark.NONE  # stays in the source with its own name
    before = hash_tree(session.folder_path)
    out = tmp_path / "out"
    plan = plan_export(session, grouping, out, prefix=True)
    execute(plan, ExportConfirmation.from_user(plan))
    assert sorted(p.name for p in (out / "Day").iterdir()) == [
        "2026-06-01_0001_b.JPG", "2026-06-02_0002_a.JPG", "2026-06-02_0002_a.RAF", "2026-06-02_0002_a.RAF.xmp"]
    assert sorted(p.name for p in session.folder_path.iterdir()) == ["c.JPG"]
    assert hash_tree(session.folder_path) == {"c.JPG": before["c.JPG"]}
