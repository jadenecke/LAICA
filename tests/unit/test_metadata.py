"""Metadata reading (T019): research R5."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from laica.core.metadata import read_metadata
from laica.core.scanner import scan_folder
from tests.helpers.files import touch_files
from tests.helpers.raw_fixtures import ExifInfo, make_cr3, make_dng, make_raf, write_jpeg

EXIF = ExifInfo(
    capture_time=datetime(2026, 5, 17, 14, 30, 5), subsec="42", make="LAICA Test",
    model="Synthetic One", serial="SN123456", orientation=6,
)


def _item(folder: Path):
    (it,) = scan_folder(folder)
    return it


def test_jpeg_exif(photo_dir: Path) -> None:
    write_jpeg(photo_dir / "A.JPG", 640, 480, exif=EXIF)
    meta = read_metadata(_item(photo_dir), photo_dir)
    assert meta.capture_time == datetime(2026, 5, 17, 14, 30, 5, 420000)
    assert not meta.is_fallback
    assert meta.subsec == "42"
    assert meta.orientation == 6
    assert (meta.make, meta.model, meta.body_serial) == ("LAICA Test", "Synthetic One", "SN123456")
    # Orientation 6 rotates by 90°, so the full size is reported upright.
    assert (meta.full_width, meta.full_height) == (480, 640)


def test_dng_exif_and_full_size(photo_dir: Path) -> None:
    make_dng(photo_dir / "R.DNG", width=600, height=400, preview_size=(160, 107),
             exif=ExifInfo(orientation=1))
    meta = read_metadata(_item(photo_dir), photo_dir)
    assert meta.capture_time == datetime(2026, 5, 17, 14, 30, 5, 420000)
    assert meta.body_serial == "SN123456"
    assert (meta.full_width, meta.full_height) == (600, 400)


def test_pair_uses_jpeg_exif_and_raw_size(photo_dir: Path) -> None:
    write_jpeg(photo_dir / "P.JPG", 300, 200, exif=ExifInfo(capture_time=datetime(2025, 1, 2, 3, 4, 5), orientation=1))
    make_dng(photo_dir / "P.DNG", width=600, height=400)
    meta = read_metadata(_item(photo_dir), photo_dir)
    assert meta.capture_time == datetime(2025, 1, 2, 3, 4, 5, 420000)
    assert (meta.full_width, meta.full_height) == (600, 400)


def test_cr3_box_reader(photo_dir: Path) -> None:
    make_cr3(photo_dir / "C.CR3", exif=EXIF)
    meta = read_metadata(_item(photo_dir), photo_dir)
    assert meta.capture_time == datetime(2026, 5, 17, 14, 30, 5, 420000)
    assert meta.make == "LAICA Test" and meta.model == "Synthetic One"
    assert meta.body_serial == "SN123456"
    assert meta.orientation == 6
    assert meta.shutter_count == "1230045"


def test_raf_embedded_exif(photo_dir: Path) -> None:
    make_raf(photo_dir / "F.RAF", exif=EXIF)
    meta = read_metadata(_item(photo_dir), photo_dir)
    assert meta.capture_time == datetime(2026, 5, 17, 14, 30, 5, 420000)
    assert meta.body_serial == "SN123456"


def test_corrupt_file_falls_back_to_mtime(photo_dir: Path) -> None:
    (p,) = touch_files(photo_dir, ["BROKEN.JPG"], size=40)
    meta = read_metadata(_item(photo_dir), photo_dir)
    assert meta.is_fallback
    assert meta.capture_time is not None
    assert abs(meta.capture_time.timestamp() - p.stat().st_mtime) < 2
    assert meta.make is None and meta.body_serial is None


def test_missing_capture_time_falls_back(photo_dir: Path) -> None:
    write_jpeg(photo_dir / "N.JPG", 100, 80, exif=ExifInfo(capture_time=None, subsec=None))
    meta = read_metadata(_item(photo_dir), photo_dir)
    assert meta.is_fallback
    assert meta.make == "LAICA Test"
