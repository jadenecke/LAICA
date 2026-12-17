"""Scanning and pairing (T018): FR-002, FR-003 and the spec's edge cases."""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.core.models import FileRole, PairType
from laica.core.scanner import FolderUnavailableError, diff_scan, scan_folder
from tests.helpers.files import touch_files


def _by_key(items):
    return {it.base_key: it for it in items}


def test_case_insensitive_pairing(photo_dir: Path) -> None:
    touch_files(photo_dir, ["img_0001.jpg", "IMG_0001.CR3"])
    items = scan_folder(photo_dir)
    assert len(items) == 1
    it = items[0]
    assert it.base_key == "img_0001"
    assert it.pair_type is PairType.JPEG_RAW
    assert it.display_name == "img_0001"  # taken from the first JPEG
    assert it.preview_source.name == "img_0001.jpg"


def test_single_types(photo_dir: Path) -> None:
    touch_files(photo_dir, ["A.NEF", "B.JPEG", "C.jpg", "C.dng"])
    items = _by_key(scan_folder(photo_dir))
    assert items["a"].pair_type is PairType.RAW_ONLY
    assert items["b"].pair_type is PairType.JPEG_ONLY
    assert items["c"].pair_type is PairType.JPEG_RAW


def test_several_files_share_one_base_name(photo_dir: Path) -> None:
    touch_files(photo_dir, ["IMG_0001.CR3", "IMG_0001.DNG", "IMG_0001.JPG"])
    (it,) = scan_folder(photo_dir)
    assert sorted(f.name for f in it.files) == ["IMG_0001.CR3", "IMG_0001.DNG", "IMG_0001.JPG"]
    assert it.preview_source.name == "IMG_0001.JPG"


def test_raw_only_preview_source_is_alphabetically_first_raw(photo_dir: Path) -> None:
    touch_files(photo_dir, ["X.DNG", "X.CR3"])
    (it,) = scan_folder(photo_dir)
    assert it.preview_source.name == "X.CR3"
    assert it.display_name == "X"


def test_sidecars_shared_and_file_specific(photo_dir: Path) -> None:
    touch_files(photo_dir, ["IMG_1.JPG", "IMG_1.CR3", "IMG_1.xmp", "IMG_1.CR3.xmp"])
    (it,) = scan_folder(photo_dir)
    sidecars = {f.name: f for f in it.files if f.role is FileRole.SIDECAR}
    assert sidecars["IMG_1.xmp"].sidecar_of is None
    assert sidecars["IMG_1.CR3.xmp"].sidecar_of == "IMG_1.CR3"


def test_sidecar_tied_to_file_case_insensitively(photo_dir: Path) -> None:
    touch_files(photo_dir, ["img_2.cr3", "IMG_2.CR3.XMP"])
    (it,) = scan_folder(photo_dir)
    (sc,) = it.sidecars
    assert sc.sidecar_of == "img_2.cr3"


def test_orphan_sidecar_creates_no_item(photo_dir: Path) -> None:
    touch_files(photo_dir, ["LONELY.xmp", "OTHER.CR2.xmp"])
    assert scan_folder(photo_dir) == []


def test_unsupported_files_ignored_and_subfolders_listed(photo_dir: Path) -> None:
    touch_files(photo_dir, ["notes.txt", "A.JPG", "movie.mp4", ".DS_Store"])
    sub = photo_dir / "sub"
    touch_files(sub, ["B.JPG", "clip.mp4"])
    assert [it.base_key for it in scan_folder(photo_dir)] == ["a", "sub/b"]  # feature 012
    assert [it.base_key for it in scan_folder(photo_dir, subfolders=False)] == ["a"]


def test_dotted_base_names(photo_dir: Path) -> None:
    touch_files(photo_dir, ["IMG.0001.JPG", "IMG.0001.CR3", "IMG.0001.xmp"])
    (it,) = scan_folder(photo_dir)
    assert it.base_key == "img.0001"
    assert len(it.files) == 3


def test_file_size_and_mtime_from_stat(photo_dir: Path) -> None:
    (p,) = touch_files(photo_dir, ["A.JPG"], size=123)
    (it,) = scan_folder(photo_dir)
    f = it.files[0]
    assert f.size_bytes == 123
    assert f.mtime_ns == p.stat().st_mtime_ns


def test_items_ordered_by_file_name(photo_dir: Path) -> None:
    touch_files(photo_dir, ["c.jpg", "A.jpg", "b.jpg"])
    assert [it.base_key for it in scan_folder(photo_dir)] == ["a", "b", "c"]


def test_unavailable_folder(tmp_path: Path) -> None:
    with pytest.raises(FolderUnavailableError):
        scan_folder(tmp_path / "does-not-exist")
    f = tmp_path / "file.txt"
    f.write_text("x")
    with pytest.raises(FolderUnavailableError):
        scan_folder(f)


def test_diff_scan(photo_dir: Path) -> None:
    touch_files(photo_dir, ["A.JPG", "B.JPG", "C.JPG"])
    old = scan_folder(photo_dir)
    (photo_dir / "A.JPG").unlink()
    touch_files(photo_dir, ["D.JPG"])
    touch_files(photo_dir, ["B.JPG"], size=77)
    touch_files(photo_dir, ["C.CR3"])
    new = scan_folder(photo_dir)
    d = diff_scan(old, new)
    assert [it.base_key for it in d.added] == ["d"]
    assert d.removed == ["a"]
    assert sorted(it.base_key for it in d.changed) == ["b", "c"]
    assert not diff_scan(new, new)


# -- feature 012: subfolders (contracts/scan-rules.md) ----------------------------------------


def test_tree_is_listed_depth_first_in_natural_order(tmp_path: Path) -> None:
    from laica.core.scanner import scan_tree
    from tests.helpers.trees import quickstart_tree

    root = quickstart_tree(tmp_path / "tree")
    result = scan_tree(root)
    keys = [it.base_key for it in result.items]
    assert len(keys) == 15  # not the photos in .hidden and @eaDir
    folders = [it.subfolder for it in result.items]
    assert folders == [""] * 3 + ["Card2"] * 5 + ["Card10"] * 5 + ["Card10/Detail"] * 2
    assert "card10/detail/img_0001" in keys
    assert result.directories == ["", "Card2", "Card10", "Card10/Detail"]
    assert not result.over_limit and not result.unreadable


def test_same_name_in_two_folders_are_two_photos_paired_per_folder(tmp_path: Path) -> None:
    from tests.helpers.trees import Shot, make_tree

    make_tree(tmp_path, [Shot("A/IMG_1", raw=True), Shot("B/IMG_1")],
              sidecars={"B/IMG_1.JPG.xmp": "<x/>", "IMG_1.xmp": "<x/>"})
    items = {it.base_key: it for it in scan_folder(tmp_path)}
    assert set(items) == {"a/img_1", "b/img_1"}  # the root sidecar alone is no photo
    assert sorted(f.name for f in items["a/img_1"].files) == ["A/IMG_1.DNG", "A/IMG_1.JPG"]
    b = items["b/img_1"]
    assert [f.name for f in b.files] == ["B/IMG_1.JPG", "B/IMG_1.JPG.xmp"]
    assert b.files[1].sidecar_of == "B/IMG_1.JPG"
    assert b.display_name == "IMG_1" and b.subfolder == "B"


def test_linked_and_system_folders_are_skipped(tmp_path: Path) -> None:
    from tests.helpers.trees import Shot, make_tree

    make_tree(tmp_path / "shoot", [Shot("IMG_1"), Shot("$RECYCLE.BIN/IMG_2"), Shot("lost+found/IMG_3")])
    make_tree(tmp_path / "elsewhere", [Shot("IMG_9")])
    (tmp_path / "shoot" / "link").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    assert [it.base_key for it in scan_folder(tmp_path / "shoot")] == ["img_1"]


def test_unreadable_subfolder_is_reported_and_skipped(tmp_path: Path) -> None:
    import os

    from laica.core.scanner import scan_tree
    from tests.helpers.trees import Shot, make_tree

    make_tree(tmp_path, [Shot("IMG_1"), Shot("locked/IMG_2")])
    os.chmod(tmp_path / "locked", 0)
    try:
        result = scan_tree(tmp_path)
    finally:
        os.chmod(tmp_path / "locked", 0o755)
    assert [it.base_key for it in result.items] == ["img_1"]
    assert result.unreadable == ["locked"]


def test_limit_returns_the_own_photos_only(tmp_path: Path) -> None:
    from laica.core.scanner import scan_tree
    from tests.helpers.trees import make_tree, series

    make_tree(tmp_path, series("", 2) + series("A", 3) + series("B", 3))
    result = scan_tree(tmp_path, limit=4)
    assert result.over_limit
    assert [it.base_key for it in result.items] == ["img_0001", "img_0002"]
    assert len(scan_tree(tmp_path, limit=8).items) == 8


def test_top_level_only_and_flat_folder_unchanged(tmp_path: Path) -> None:
    from tests.helpers.trees import make_tree, series

    make_tree(tmp_path, series("", 2) + series("A", 2))
    assert [it.base_key for it in scan_folder(tmp_path, subfolders=False)] == ["img_0001", "img_0002"]
    flat = scan_folder(tmp_path, subfolders=False)
    assert all(it.subfolder == "" and "/" not in f.name for it in flat for f in it.files)
