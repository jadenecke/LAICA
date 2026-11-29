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


def test_unsupported_files_and_subfolders_ignored(photo_dir: Path) -> None:
    touch_files(photo_dir, ["notes.txt", "A.JPG", "movie.mp4", ".DS_Store"])
    sub = photo_dir / "sub"
    touch_files(sub, ["B.JPG"])
    items = scan_folder(photo_dir)
    assert [it.base_key for it in items] == ["a"]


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
