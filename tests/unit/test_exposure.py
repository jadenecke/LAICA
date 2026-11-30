"""Exposure data for the information panel (US4, research H7; T036)."""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.core.metadata import format_exposure, read_exposure
from laica.core.models import ExposureInfo
from laica.core.scanner import scan_folder
from tests.helpers.raw_fixtures import EXPOSURE, ExifInfo, make_cr3, make_dng, make_raf, write_jpeg


def _single_item(folder: Path):  # noqa: ANN202
    (item,) = scan_folder(folder)
    return item


@pytest.mark.parametrize("kind", ["jpeg", "dng", "cr3", "raf"])
def test_reads_every_field(photo_dir: Path, kind: str) -> None:
    {"jpeg": lambda: write_jpeg(photo_dir / "A.JPG", exif=EXPOSURE),
     "dng": lambda: make_dng(photo_dir / "A.DNG", exif=EXPOSURE),
     "cr3": lambda: make_cr3(photo_dir / "A.CR3", exif=EXPOSURE),
     "raf": lambda: make_raf(photo_dir / "A.RAF", exif=EXPOSURE)}[kind]()
    info = read_exposure(_single_item(photo_dir), photo_dir)
    assert info.camera == "LAICA Test Synthetic One"
    assert info.lens == "LAICA 50mm F1.8"
    assert info.focal_length_mm == pytest.approx(50)
    assert info.f_number == pytest.approx(2.8)
    assert info.exposure_time_s == pytest.approx(1 / 250)
    assert info.iso == 400
    assert info.exposure_bias_ev == pytest.approx(2 / 3)


def test_missing_values_are_none(photo_dir: Path) -> None:
    write_jpeg(photo_dir / "A.JPG", exif=ExifInfo())
    assert read_exposure(_single_item(photo_dir), photo_dir) == ExposureInfo(camera="LAICA Test Synthetic One")
    (photo_dir / "A.JPG").unlink()
    write_jpeg(photo_dir / "B.JPG")  # no EXIF at all
    assert read_exposure(_single_item(photo_dir), photo_dir) == ExposureInfo()


def test_corrupt_file_never_raises(photo_dir: Path) -> None:
    (photo_dir / "A.CR3").write_bytes(b"\0" * 100)
    assert read_exposure(_single_item(photo_dir), photo_dir) == ExposureInfo()


def test_pair_prefers_jpeg_then_raw(photo_dir: Path) -> None:
    write_jpeg(photo_dir / "A.JPG", exif=ExifInfo(iso=800))
    make_dng(photo_dir / "A.DNG", exif=EXPOSURE)
    info = read_exposure(_single_item(photo_dir), photo_dir)
    assert info.iso == 800  # from the JPEG
    assert info.lens == "LAICA 50mm F1.8"  # missing in the JPEG, taken from the RAW


def test_formatting() -> None:
    f = format_exposure(ExposureInfo(lens="L", focal_length_mm=50, f_number=2.8, exposure_time_s=1 / 250,
                                     iso=400, exposure_bias_ev=2 / 3))
    assert f == {"camera": "—", "lens": "L", "focal_length": "50 mm", "aperture": "f/2.8", "shutter": "1/250 s",
                 "iso": "ISO 400", "bias": "+0.7 EV"}
    assert format_exposure(ExposureInfo(exposure_time_s=0.6))["shutter"] == "0.6 s"
    assert format_exposure(ExposureInfo(exposure_time_s=2.5))["shutter"] == '2.5"'
    assert format_exposure(ExposureInfo(exposure_time_s=0.5))["shutter"] == "1/2 s"
    assert format_exposure(ExposureInfo(exposure_bias_ev=0.0))["bias"] == "0 EV"
    assert format_exposure(ExposureInfo(focal_length_mm=5.6))["focal_length"] == "5.6 mm"
    empty = format_exposure(ExposureInfo())
    assert set(empty.values()) == {"—"}
