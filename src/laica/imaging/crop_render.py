"""The cropped picture of an exported photo as JPEG (feature 017, research R4).

Runs in a decode-pool worker. Only photos with a JPEG get one: the full JPEG (upright), turned
and cropped (``laica.core.edits``), saved at high quality with its colour profile and EXIF kept
(orientation set to upright, since the pixels are). RAW-only photos get no picture, only the XMP
sidecar (user decision 2026-12-19: no RAW development).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from laica.core import edits
from laica.core.models import FileRole, PhotoEdit
from laica.imaging.previews import _load_jpeg_file

JPEG_QUALITY = 95
_ORIENTATION_TAG = 0x0112


def _turn_and_crop(arr: np.ndarray, edit: PhotoEdit) -> np.ndarray:
    if edit.turns:
        arr = np.rot90(arr, -edit.turns)  # numpy turns counter-clockwise: negative = clockwise
    h, w = arr.shape[:2]
    left, top, right, bottom = edits.crop_pixels(edit, w, h)
    return np.ascontiguousarray(arr[top:bottom, left:right])


def crop_jpeg_task(images: list[tuple[Path, FileRole]], edit: PhotoEdit, orientation: int, out: Path) -> None:
    """Write the cropped picture of the photo's JPEG to ``out`` (OSError when there is none)."""
    jpeg = next((p for p, role in images if role is FileRole.JPEG), None)
    if jpeg is None:
        raise OSError("the photo has no JPEG")
    with Image.open(jpeg) as im:
        icc = im.info.get("icc_profile")
        exif = im.getexif()
    img, _natural = _load_jpeg_file(jpeg, None, orientation)
    result = Image.fromarray(_turn_and_crop(np.asarray(img.convert("RGB")), edit), "RGB")
    if _ORIENTATION_TAG in exif:
        exif[_ORIENTATION_TAG] = 1
    params: dict[str, object] = {"quality": JPEG_QUALITY, "subsampling": 0, "exif": exif.tobytes()}
    if icc:
        params["icc_profile"] = icc
    with out.open("wb") as f:
        result.save(f, format="JPEG", **params)
