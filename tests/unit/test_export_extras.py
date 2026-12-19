"""Feature 017: export extras (cropped JPEG, XMP sidecar) and the flat export
(contracts/export-extras.md)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from laica.core.export import (
    ExportConfirmation,
    ExportEntry,
    PhotoStatus,
    check_target,
    execute,
    plan_export,
)
from laica.core.grouping import Grouping
from laica.core.models import CropRect, FolderSession, Group, GroupOrigin, Mark, PhotoEdit
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import hash_tree, touch_files

D = date(2026, 6, 1)
CROP = PhotoEdit(0, CropRect(0.25, 0.25, 0.5, 0.5))


@pytest.fixture
def shoot(store: SessionStore, tmp_path: Path) -> tuple[FolderSession, Grouping]:
    """a: JPG+CR3 (cropped), b: JPG (cropped), c: CR3 (rotated only), d: JPG, e: CR3 (cropped);
    a, b in one group."""
    folder = tmp_path / "shoot"
    touch_files(folder, ["a.JPG", "a.CR3", "b.JPG", "c.CR3", "d.JPG", "e.CR3"], size=64)
    session = store.open(folder, scan_folder(folder))
    items = session.item_map()
    for it in session.items:
        it.mark = Mark.KEEP
        it.full_width, it.full_height = 6000, 4000
    items["a"].edit = CROP
    items["b"].edit = CROP
    items["c"].edit = PhotoEdit(1)
    items["e"].edit = CROP
    grouping = Grouping([Group("g1", "/f", "Heron", GroupOrigin.USER, ("a", "b"), D),
                         Group("g2", "/f", None, GroupOrigin.SUGGESTED, ("c",), D),
                         Group("g3", "/f", None, GroupOrigin.SUGGESTED, ("d",), D),
                         Group("g4", "/f", None, GroupOrigin.SUGGESTED, ("e",), D)], session.items)
    return session, grouping


def _entry(plan, key: str) -> ExportEntry:  # noqa: ANN001
    return next(e for _f, e in plan.entries if e.item_key == key)


def test_cropped_jpegs_get_a_jpeg_and_raw_files_a_sidecar(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_export(session, grouping, tmp_path / "out", prefix=False)
    a, b, c, e = _entry(plan, "a"), _entry(plan, "b"), _entry(plan, "c"), _entry(plan, "e")
    assert [(x.kind, x.name) for x in a.extras] == [("jpg", "a_crop.jpg"), ("xmp", "a.xmp")]
    assert [(x.kind, x.name) for x in b.extras] == [("jpg", "b_crop.jpg")]
    assert c.extras == ()  # rotated only: nothing extra
    assert [(x.kind, x.name) for x in e.extras] == [("xmp", "e.xmp")]  # RAW only: the sidecar only
    assert plan.extras_count("jpg") == 2 and plan.extras_count("xmp") == 2
    assert plan.extra_bytes == sum(x.estimated_bytes for x in (*a.extras, *b.extras, *e.extras)) > 0


def test_names_follow_the_prefix_and_clashes(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    target = tmp_path / "out"
    (target / "Heron").mkdir(parents=True)
    (target / "Heron" / "a_crop.jpg").write_bytes(b"x")  # taken: a clash suffix
    (target / "Heron" / "b.JPG").write_bytes(b"x")  # b becomes "b (2).JPG"
    plan = plan_export(session, grouping, target, prefix=False)
    a, b = _entry(plan, "a"), _entry(plan, "b")
    assert a.extras[0].name == "a_crop (2).jpg"
    assert b.target_names == ("b (2).JPG",) and b.extras[0].name == "b (2)_crop.jpg"
    numbered = plan_export(session, grouping, tmp_path / "out2", prefix=True)
    an = _entry(numbered, "a")
    assert an.extras[0].name == an.target_names[0].rsplit(".", 1)[0] + "_crop.jpg"


def test_a_taken_sidecar_name_is_skipped_with_a_note(store: SessionStore, tmp_path: Path) -> None:
    folder = tmp_path / "shoot"
    touch_files(folder, ["a.JPG", "a.CR3", "a.xmp"], size=64)  # the photo brings its own sidecar
    session = store.open(folder, scan_folder(folder))
    it = session.items[0]
    it.mark, it.edit, it.full_width, it.full_height = Mark.KEEP, CROP, 600, 400
    plan = plan_export(session, Grouping([], session.items), tmp_path / "out")
    e = plan.entries[0][1]
    assert [x.kind for x in e.extras] == ["jpg"] and e.notes and "a.xmp" in e.notes[0]


def test_execute_writes_extras_after_the_move_and_reports_failures(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    before = hash_tree(session.folder_path)
    plan = plan_export(session, grouping, tmp_path / "out")
    rendered: list[tuple[str, list[str]]] = []

    def render(entry: ExportEntry, images: list[Path], part: Path) -> None:
        rendered.append((entry.item_key, [p.name for p in images]))
        if entry.item_key == "b":
            raise OSError("no pixels")
        part.write_bytes(b"JPG")

    result = execute(plan, ExportConfirmation.from_user(plan), render=render)
    assert all(p.status is PhotoStatus.MOVED for p in result.photos)
    heron = tmp_path / "out" / "Heron"
    assert (heron / "a_crop.jpg").read_bytes() == b"JPG" and (heron / "a.xmp").is_file()
    assert ("a", ["a.JPG", "a.CR3"]) in rendered
    b = next(p for p in result.photos if p.item_key == "b")
    assert b.extra_errors and not (heron / "b_crop.jpg").exists()
    assert not [k for k, _i in rendered if k == "e"]  # RAW only: never rendered
    assert list((tmp_path / "out").rglob("e.xmp"))
    assert not [p for p in heron.iterdir() if p.name.startswith(".")]  # no part file left
    moved = {p.name for p in heron.iterdir()}
    assert {"a.JPG", "a.CR3", "b.JPG"} <= moved and before  # originals exported as before


def test_flat_export_puts_everything_into_the_target(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    target = tmp_path / "out"
    target.mkdir()
    (target / "d.JPG").write_bytes(b"x")
    plan = plan_export(session, grouping, target, flat=True, prefix=False)
    assert plan.flat and [f.name for f in plan.folders] == [""]
    names = [n for _f, e in plan.entries for n in (*e.target_names, *(x.name for x in e.extras))]
    assert len(names) == len({n.lower() for n in names}) and "d (2).JPG" in names
    result = execute(plan, ExportConfirmation.from_user(plan), render=lambda _e, _i, part: part.write_bytes(b"P"))
    assert all(p.status is PhotoStatus.MOVED for p in result.photos)
    assert not [p for p in target.iterdir() if p.is_dir()]  # no sub-folders
    numbered = plan_export(session, grouping, tmp_path / "out2", flat=True, prefix=True)
    numbers = [e.number for _f, e in numbered.entries]
    assert numbers == list(range(1, len(numbers) + 1))


def test_space_check_counts_written_files_on_the_same_drive(shoot, tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    session, _grouping = shoot
    import shutil

    from laica.core import export as export_mod

    monkeypatch.setattr(export_mod.shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(10, 0, 5))  # type: ignore[attr-defined]
    assert check_target(session.folder_path, tmp_path / "out", 1, extra_bytes=100)
    assert not check_target(session.folder_path, tmp_path / "out", 1, extra_bytes=0)
