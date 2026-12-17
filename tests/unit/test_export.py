"""Export: plan and execute (feature 003, T041, contracts/export-layout.md, research G11–G13)."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pytest

from laica.core import export as export_mod
from laica.core.export import (
    SINGLES,
    ExportConfirmation,
    ExportTargetError,
    PhotoStatus,
    check_target,
    default_target,
    execute,
    plan_export,
    sanitise_folder_name,
)
from laica.core.finalize import ConfirmationMismatchError
from laica.core.grouping import Grouping
from laica.core.models import FolderSession, Group, GroupOrigin, Mark
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import hash_tree, touch_files

D = date(2026, 6, 1)


def _session(store: SessionStore, folder: Path, names: list[str]) -> FolderSession:
    touch_files(folder, names, size=64)
    return store.open(folder, scan_folder(folder))


def _group(gid: str, keys: tuple[str, ...], name: str | None = None) -> Group:
    return Group(gid, "/f", name, GroupOrigin.USER if name else GroupOrigin.SUGGESTED, keys, D)


def _mark(session: FolderSession, marks: dict[str, Mark]) -> None:
    for it in session.items:
        it.mark = marks.get(it.base_key, Mark.NONE)


@pytest.fixture
def shoot(store: SessionStore, tmp_path: Path) -> tuple[FolderSession, Grouping]:
    """Groups: heron (a, b, c), duck (d, e), single f, single g; a is JPG+CR3+XMP."""
    folder = tmp_path / "shoot"
    session = _session(store, folder, ["a.JPG", "a.CR3", "a.xmp", "b.JPG", "c.JPG", "d.JPG", "e.JPG",
                                       "f.JPG", "g.CR3"])
    grouping = Grouping([_group("g1", ("a", "b", "c"), "Heron"), _group("g2", ("d", "e"), "Duck"),
                         _group("g3", ("f",)), _group("g4", ("g",))], session.items)
    _mark(session, {"a": Mark.KEEP, "b": Mark.KEEP, "c": Mark.REJECT, "d": Mark.KEEP, "f": Mark.KEEP})
    return session, grouping


def _folders(plan) -> dict[str, list[str]]:  # noqa: ANN001
    return {f.name: [e.item_key for e in f.entries] for f in plan.folders}


# -- plan ----------------------------------------------------------------------------------------


def test_plan_layout(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_export(session, grouping, tmp_path / "out")
    # Duck has one keeper but two members: its own folder. f is alone in its group: Singles.
    assert _folders(plan) == {"Heron": ["a", "b"], "Duck": ["d"], SINGLES: ["f"]}
    a = plan.folders[0].entries[0]
    assert sorted(f.name for f in a.files) == ["a.CR3", "a.JPG", "a.xmp"]  # the whole stack
    assert plan.unmarked_count == 2  # e and g
    assert plan.photo_count == 4
    assert plan.total_bytes == 64 * 6


def test_plan_uses_edited_names(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_export(session, grouping, tmp_path / "out", names={"g1": "Grey heron"})
    assert "Grey heron" in _folders(plan)


def test_target_inside_source_is_refused(shoot) -> None:  # noqa: ANN001
    session, grouping = shoot
    with pytest.raises(ExportTargetError):
        plan_export(session, grouping, session.folder_path)
    with pytest.raises(ExportTargetError):
        plan_export(session, grouping, session.folder_path / "export")


@pytest.mark.parametrize(("name", "expected"), [
    ('Heron: "take-off"?', "Heron- -take-off--"),
    ("a/b\\c|d*e<f>g", "a-b-c-d-e-f-g"),
    ("  trailing dots...  ", "trailing dots"),
    ("CON", "CON_"), ("com1.txt", "com1.txt_"), ("lpt9", "lpt9_"), ("CONSOLE", "CONSOLE"),
    ("", "Group"), ("...", "Group"), ("x" * 200, "x" * 120),
    ("tab\there", "tab-here"),
])
def test_sanitise_folder_name(name: str, expected: str) -> None:
    assert sanitise_folder_name(name) == expected


def test_duplicate_names_and_reserved_singles(store: SessionStore, tmp_path: Path) -> None:
    session = _session(store, tmp_path / "s", ["a.JPG", "b.JPG", "c.JPG", "d.JPG", "e.JPG", "f.JPG", "g.JPG"])
    grouping = Grouping([_group("g1", ("a", "b"), "Birds"), _group("g2", ("c", "d"), "birds"),
                         _group("g3", ("e", "f"), "Singles"), _group("g4", ("g",))], session.items)
    _mark(session, {k: Mark.KEEP for k in "abcdefg"})
    plan = plan_export(session, grouping, tmp_path / "out")
    assert list(_folders(plan)) == ["Birds", "birds (2)", "Singles (2)", SINGLES]
    assert [f.renamed for f in plan.folders] == [False, True, True, False]


def test_existing_folder_is_reused_and_clashing_files_renamed(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    out = tmp_path / "out"
    touch_files(out / "Heron", ["a.JPG"])  # from an earlier export
    plan = plan_export(session, grouping, out)
    heron = next(f for f in plan.folders if f.name == "Heron")
    assert heron.exists
    entry = heron.entries[0]
    # The whole photo gets the suffix, so its files keep matching names.
    assert sorted(entry.target_names) == ["a (2).CR3", "a (2).JPG", "a (2).xmp"]
    assert not next(f for f in plan.folders if f.name == "Duck").exists


def test_default_target_and_check(tmp_path: Path) -> None:
    src = tmp_path / "Shoot 12"
    src.mkdir()
    assert default_target(src) == tmp_path / "Shoot 12 — export"
    assert default_target(src, tmp_path / "elsewhere") == tmp_path / "elsewhere" / "Shoot 12 — export"
    assert check_target(src, tmp_path / "out", 10) == []
    assert check_target(src, src / "x", 10)  # inside the source: a problem


# -- execute -------------------------------------------------------------------------------------


def test_execute_moves_kept_photos_byte_identical(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    before = hash_tree(session.folder_path)
    out = tmp_path / "out"
    plan = plan_export(session, grouping, out)
    progress: list[tuple[int, int]] = []
    result = execute(plan, ExportConfirmation.from_user(plan), progress=lambda d, t: progress.append((d, t)))
    assert sorted(result.moved_keys) == ["a", "b", "d", "f"]
    after = hash_tree(out)
    assert after == {
        "Heron/a.JPG": before["a.JPG"], "Heron/a.CR3": before["a.CR3"], "Heron/a.xmp": before["a.xmp"],
        "Heron/b.JPG": before["b.JPG"], "Duck/d.JPG": before["d.JPG"], "Singles/f.JPG": before["f.JPG"],
    }
    assert sorted(p.name for p in session.folder_path.iterdir()) == ["c.JPG", "e.JPG", "g.CR3"]
    assert progress[-1] == (4, 4)
    assert all(r.status is PhotoStatus.MOVED for r in result.photos)


def test_confirmation_is_bound_to_the_plan(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_export(session, grouping, tmp_path / "out")
    other = plan_export(session, grouping, tmp_path / "out")
    with pytest.raises(ConfirmationMismatchError):
        execute(plan, ExportConfirmation.from_user(other))
    with pytest.raises(TypeError):
        ExportConfirmation(plan.id, object())
    assert not (tmp_path / "out").exists()


def test_changed_photo_is_skipped(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_export(session, grouping, tmp_path / "out")
    b = session.folder_path / "b.JPG"
    b.write_bytes(b"edited meanwhile")
    result = execute(plan, ExportConfirmation.from_user(plan))
    status = {r.item_key: r.status for r in result.photos}
    assert status["b"] is PhotoStatus.SKIPPED_CHANGED
    assert b.exists() and b.read_bytes() == b"edited meanwhile"


def test_a_failing_file_moves_the_photo_back(shoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    session, grouping = shoot
    before = hash_tree(session.folder_path)
    plan = plan_export(session, grouping, tmp_path / "out")
    real = export_mod.fs_move.move

    def flaky(src: Path, dst: Path) -> None:
        if src.name == "a.xmp":
            raise PermissionError(13, "denied", str(src))
        real(src, dst)

    monkeypatch.setattr(export_mod.fs_move, "move", flaky)
    result = execute(plan, ExportConfirmation.from_user(plan))
    a = next(r for r in result.photos if r.item_key == "a")
    assert a.status is PhotoStatus.FAILED and "denied" in a.reason
    for name in ("a.JPG", "a.CR3", "a.xmp"):  # never split: everything back at the source
        assert hash_tree(session.folder_path)[name] == before[name]
    assert not list((tmp_path / "out" / "Heron").glob("a.*"))
    assert "b" in result.moved_keys


def test_cancel_stops_between_photos(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_export(session, grouping, tmp_path / "out")
    done: list[int] = []
    result = execute(plan, ExportConfirmation.from_user(plan), progress=lambda d, _t: done.append(d),
                     cancelled=lambda: len(done) >= 2)
    assert result.cancelled
    assert len(result.moved_keys) == 2
    assert all(r.status is PhotoStatus.MOVED for r in result.photos)


def test_stale_part_files_are_removed(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    out = tmp_path / "out"
    stale = touch_files(out / "Heron", [".a.JPG.laica-part"])[0]
    plan = plan_export(session, grouping, out)
    execute(plan, ExportConfirmation.from_user(plan))
    assert not stale.exists()


def test_never_overwrites_a_file_that_appeared_after_planning(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    out = tmp_path / "out"
    plan = plan_export(session, grouping, out)
    touch_files(out / "Duck", ["d.JPG"], size=5)  # appears between overview and move
    result = execute(plan, ExportConfirmation.from_user(plan))
    d = next(r for r in result.photos if r.item_key == "d")
    assert d.status is PhotoStatus.FAILED
    assert (out / "Duck" / "d.JPG").stat().st_size == 5
    assert (session.folder_path / "d.JPG").exists()


def test_cross_volume_path(shoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    session, grouping = shoot
    monkeypatch.setattr(export_mod.fs_move, "same_volume", lambda _a, _b: False)
    before = hash_tree(session.folder_path)
    plan = plan_export(session, grouping, tmp_path / "out")
    execute(plan, ExportConfirmation.from_user(plan))
    assert hash_tree(tmp_path / "out")["Heron/a.CR3"] == before["a.CR3"]
    assert not (session.folder_path / "a.CR3").exists()
    assert os.path.exists(tmp_path / "out" / "Singles" / "f.JPG")


def test_store_records_the_export(shoot, store: SessionStore, tmp_path: Path) -> None:  # noqa: ANN001
    """T048: moved photos leave the session; export_log keeps where they went (one transaction)."""
    session, grouping = shoot
    store.save_groups(session.folder_path, grouping.groups)
    plan = plan_export(session, grouping, tmp_path / "out")
    result = execute(plan, ExportConfirmation.from_user(plan))
    store.apply_export_result(session.folder_path, result, plan)
    assert sorted(store.stored_marks(session.folder_path)) == ["c", "e", "g"]
    log = {row[0]: row for row in store.export_log(session.folder_path)}
    assert sorted(log) == ["a", "b", "d", "f"]
    assert log["a"][1] == str(tmp_path / "out" / "Heron" / "a.JPG") and log["a"][2] == "Heron"
    assert log["a"][3] is Mark.KEEP
    groups = {g.id: g.members for g in store.load_groups(session.folder_path)}
    assert groups == {"g1": ("c",), "g2": ("e",), "g4": ("g",)}  # g3 (only f) is gone


# -- feature 009: scope ------------------------------------------------------------------------


def test_plan_limited_to_one_group(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    plan = plan_export(session, grouping, tmp_path / "out", only=frozenset({"d", "e"}))
    assert _folders(plan) == {"Duck": ["d"]}
    assert plan.unmarked_count == 1  # e only; the other groups' unmarked photos are out of scope


def test_plan_without_scope_is_unchanged(shoot, tmp_path: Path) -> None:  # noqa: ANN001
    session, grouping = shoot
    assert _folders(plan_export(session, grouping, tmp_path / "out", only=None)) == _folders(
        plan_export(session, grouping, tmp_path / "out"))


# -- feature 012: a tree exports flat, the folder in the group names -----------------------------


def test_a_tree_exports_flat_with_folder_names(store: SessionStore, tmp_path: Path) -> None:
    from tests.helpers.trees import Shot, make_tree

    root = make_tree(tmp_path / "tree", [Shot("O1"), Shot("O2"), Shot("A/X1"), Shot("A/X2"),
                                         Shot("A/IMG_1"), Shot("B/IMG_1")])
    session = store.open(root, scan_folder(root))
    by_key = {it.base_key: it for it in session.items}
    groups = [Group("own", "/f", None, GroupOrigin.SUGGESTED, ("o1", "o2"), D),
              Group("ga", "/f", None, GroupOrigin.SUGGESTED, ("a/x1", "a/x2"), D),
              Group("sa", "/f", None, GroupOrigin.SUGGESTED, ("a/img_1",), D),
              Group("sb", "/f", None, GroupOrigin.SUGGESTED, ("b/img_1",), D)]
    grouping = Grouping(groups, session.items)
    for it in by_key.values():
        it.mark = Mark.KEEP
    plan = plan_export(session, grouping, tmp_path / "out")
    folders = _folders(plan)
    a_name = grouping.display_name(grouping.by_id("ga"))
    assert a_name.startswith("A · Undated Series ")
    assert set(folders) == {grouping.display_name(grouping.by_id("own")), a_name, SINGLES}
    assert not grouping.display_name(grouping.by_id("own")).startswith("A")  # own photos: no label
    assert sorted(folders[SINGLES]) == ["a/img_1", "b/img_1"]
    singles = next(f for f in plan.folders if f.name == SINGLES)
    assert sorted(n for e in singles.entries for n in e.target_names) == ["IMG_1 (2).JPG", "IMG_1.JPG"]
    assert all("/" not in n for f in plan.folders for e in f.entries for n in e.target_names)
    # A user's name is never prefixed.
    renamed = Grouping([g if g.id != "ga" else Group("ga", "/f", "First dance", GroupOrigin.USER, g.members, D)
                        for g in groups], session.items)
    assert "First dance" in _folders(plan_export(session, renamed, tmp_path / "out"))
    # The target may not be anywhere inside the tree.
    with pytest.raises(ExportTargetError):
        plan_export(session, grouping, root / "A" / "out")
    # Executed: every file lands flat in its group folder or Singles.
    result = execute(plan, ExportConfirmation.from_user(plan))
    assert all(r.status is PhotoStatus.MOVED for r in result.photos)
    out = sorted(hash_tree(tmp_path / "out"))
    assert out == sorted([f"{grouping.display_name(grouping.by_id('own'))}/O1.JPG",
                          f"{grouping.display_name(grouping.by_id('own'))}/O2.JPG",
                          f"{a_name}/X1.JPG", f"{a_name}/X2.JPG",
                          f"{SINGLES}/IMG_1.JPG", f"{SINGLES}/IMG_1 (2).JPG"])
