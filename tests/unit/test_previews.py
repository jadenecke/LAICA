"""Preview loading (T020): research R3/R4, FR-010c."""

from __future__ import annotations

from pathlib import Path

from laica.core.metadata import read_metadata
from laica.core.models import PreviewState
from laica.core.scanner import scan_folder
from laica.imaging.previews import PreviewFailure, PreviewImage, load_preview
from tests.helpers.files import touch_files
from tests.helpers.raw_fixtures import ExifInfo, make_dng, write_jpeg


def _item(folder: Path):
    (it,) = scan_folder(folder)
    meta = read_metadata(it, folder)
    it.full_width, it.full_height, it.orientation = meta.full_width, meta.full_height, meta.orientation
    return it


def test_jpeg_scaled_to_max_edge(photo_dir: Path) -> None:
    write_jpeg(photo_dir / "A.JPG", 2000, 1200, exif=ExifInfo(orientation=1))
    res = load_preview(_item(photo_dir), photo_dir, 512)
    assert isinstance(res, PreviewImage)
    assert max(res.width, res.height) == 512
    assert res.width > res.height
    assert res.is_full_resolution  # the JPEG itself is full size


def test_full_resolution_when_max_edge_none(photo_dir: Path) -> None:
    write_jpeg(photo_dir / "A.JPG", 1000, 600, exif=ExifInfo(orientation=1))
    res = load_preview(_item(photo_dir), photo_dir, None)
    assert isinstance(res, PreviewImage)
    assert (res.width, res.height) == (1000, 600)


def test_orientation_applied(photo_dir: Path) -> None:
    write_jpeg(photo_dir / "A.JPG", 400, 200, exif=ExifInfo(orientation=6))
    res = load_preview(_item(photo_dir), photo_dir, None)
    assert isinstance(res, PreviewImage)
    assert (res.width, res.height) == (200, 400)


def test_raw_embedded_preview(photo_dir: Path) -> None:
    make_dng(photo_dir / "R.DNG", width=600, height=400)
    res = load_preview(_item(photo_dir), photo_dir, 256)
    assert isinstance(res, PreviewImage)
    assert max(res.width, res.height) == 256
    assert res.is_full_resolution


def test_small_embedded_preview_is_not_full_resolution(photo_dir: Path) -> None:
    make_dng(photo_dir / "small-preview.DNG", width=600, height=400, preview_size=(160, 107))
    res = load_preview(_item(photo_dir), photo_dir, None)
    assert isinstance(res, PreviewImage)
    assert (res.width, res.height) == (160, 107)
    assert not res.is_full_resolution


def test_corrupt_file_returns_error(photo_dir: Path) -> None:
    touch_files(photo_dir, ["BAD.JPG"], size=64)
    res = load_preview(_item(photo_dir), photo_dir, 256)
    assert isinstance(res, PreviewFailure)
    assert res.state is PreviewState.ERROR


def test_raw_without_preview_returns_no_preview(photo_dir: Path) -> None:
    touch_files(photo_dir, ["X.CR2"], size=64)  # not a decodable RAW
    res = load_preview(_item(photo_dir), photo_dir, 256)
    assert isinstance(res, PreviewFailure)
    assert res.state in (PreviewState.NO_PREVIEW, PreviewState.ERROR)
