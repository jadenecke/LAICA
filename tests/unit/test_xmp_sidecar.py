"""Feature 017: the XMP sidecar (contracts/export-extras.md)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from laica.core import xmp_sidecar
from laica.core.models import CropRect, PhotoEdit

RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"


def _attrs(text: str) -> dict[str, str]:
    desc = ET.fromstring(text).find(f".//{RDF}Description")
    assert desc is not None
    return {k.split("}")[-1]: v for k, v in desc.attrib.items()}


def _crop(a: dict[str, str]) -> tuple[float, float, float, float]:
    return float(a["CropLeft"]), float(a["CropTop"]), float(a["CropRight"]), float(a["CropBottom"])


def test_crop_orientation_and_rating() -> None:
    a = _attrs(xmp_sidecar.packet(PhotoEdit(0, CropRect(0.1, 0.2, 0.5, 0.4)), 1, 4))
    assert a["Rating"] == "4" and a["Orientation"] == "1" and a["HasCrop"] == "True"
    assert _crop(a) == pytest.approx((0.1, 0.2, 0.6, 0.6))


def test_camera_orientation_maps_the_crop_to_the_stored_frame() -> None:
    # Stored landscape, shown turned clockwise (EXIF 6): the shown picture's top-left quarter is
    # the stored image's bottom-left quarter.
    a = _attrs(xmp_sidecar.packet(PhotoEdit(0, CropRect(0.0, 0.0, 0.5, 0.5)), 6, 0))
    assert a["Orientation"] == "6"
    assert _crop(a) == pytest.approx((0.0, 0.5, 0.5, 1.0))
    turned = _attrs(xmp_sidecar.packet(PhotoEdit(1, CropRect(0.0, 0.0, 1.0, 1.0)), 6, 0))
    assert turned["Orientation"] == "3"


def test_write_never_overwrites(tmp_path: Path) -> None:
    path = tmp_path / "IMG_1.xmp"
    xmp_sidecar.write(path, "a")
    with pytest.raises(FileExistsError):
        xmp_sidecar.write(path, "b")
    assert path.read_text(encoding="utf-8") == "a"
