"""Feature 017: the cropped JPEG (research R4)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from laica.core.models import CropRect, FileRole, PhotoEdit
from laica.imaging.crop_render import crop_jpeg_task
from tests.helpers.raw_fixtures import ExifInfo, make_dng, write_jpeg


def _quadrant_jpeg(path: Path, w: int = 400, h: int = 200) -> None:
    arr = np.zeros((h, w, 3), np.uint8)
    arr[: h // 2, : w // 2] = (255, 0, 0)  # top-left red
    arr[: h // 2, w // 2:] = (0, 255, 0)  # top-right green
    arr[h // 2:, :] = (0, 0, 255)  # bottom blue
    Image.fromarray(arr).save(path, quality=95)


def test_jpeg_crop_turn_and_size(tmp_path: Path) -> None:
    src = tmp_path / "a.JPG"
    _quadrant_jpeg(src)
    out = tmp_path / "out.part"
    crop_jpeg_task([(src, FileRole.JPEG)], PhotoEdit(0, CropRect(0.0, 0.0, 0.5, 0.5)), 1, out)
    with Image.open(out) as im:
        assert im.format == "JPEG" and im.size == (200, 100)
        r, g, b = im.convert("RGB").getpixel((100, 50))
        assert r > 200 and g < 60 and b < 60
    turned = PhotoEdit(1, CropRect(0.5, 0.0, 0.5, 0.5))  # turned clockwise: red is top-right
    crop_jpeg_task([(src, FileRole.JPEG)], turned, 1, out)
    with Image.open(out) as im:
        assert im.size == (100, 200)
        r, g, _b = im.convert("RGB").getpixel((50, 100))
        assert r > 200 and g < 60


def test_exif_is_kept_with_an_upright_orientation(tmp_path: Path) -> None:
    src = write_jpeg(tmp_path / "a.JPG", 300, 200, exif=ExifInfo(orientation=6))
    out = tmp_path / "out.part"
    crop_jpeg_task([(src, FileRole.JPEG)], PhotoEdit(0, CropRect(0.0, 0.0, 1.0, 0.5)), 6, out)
    with Image.open(out) as im:
        assert im.size == (200, 150)  # the upright (portrait) picture's top half
        assert im.getexif().get(0x0112) == 1


def test_raw_only_has_no_picture(tmp_path: Path) -> None:
    src = make_dng(tmp_path / "a.DNG")
    with pytest.raises(OSError):
        crop_jpeg_task([(src, FileRole.RAW)], PhotoEdit(0, CropRect(0.0, 0.0, 0.5, 0.5)), 1, tmp_path / "o")
