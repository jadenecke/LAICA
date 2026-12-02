"""Classification ShotInfo → ImageType (T016, contracts/type-markings.md "Order of rules")."""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.core.imagetypes import TypeKind, classify, stack_name
from laica.core.metadata import read_metadata
from laica.core.models import (
    BracketKind,
    CompositeKind,
    Drive,
    ShotInfo,
    Stack,
    StackKind,
    StackOrigin,
)
from laica.core.scanner import scan_folder
from tests.helpers.makernotes import exif_tiff, exposure, fuji, jpeg_with_exif, make_jpeg, make_raf


def test_plain_and_unknown() -> None:
    assert classify(None).kind is TypeKind.PLAIN
    t = classify(ShotInfo(make="Leica"))
    assert t.kind is TypeKind.PLAIN and t.label == "" and not t.from_camera


@pytest.mark.parametrize(("shot", "label", "description"), [
    (ShotInfo(composite=CompositeKind.HDR, composite_frames=3), "HDR", "In-camera HDR · 3 frames"),
    (ShotInfo(composite=CompositeKind.MULTI, composite_frames=4, composite_mode="light"), "MULTI",
     "Multiple exposure (light) · 4 frames"),
    (ShotInfo(composite=CompositeKind.PANORAMA, composite_frames=20, composite_mode="down 120°"), "PANO",
     "Panorama · 20 frames"),
    (ShotInfo(composite=CompositeKind.PIXEL_SHIFT), "PIXEL", "Pixel-shift result"),
    (ShotInfo(composite=CompositeKind.FOCUS_STACK, composite_frames=8), "STACK", "In-camera focus stack · 8 frames"),
    (ShotInfo(composite=CompositeKind.LOW_LIGHT), "STACK", "In-camera low-light stack"),
    (ShotInfo(composite=CompositeKind.GENERAL, composite_frames=5), "COMP", "Composite · 5 frames"),
])
def test_composites(shot: ShotInfo, label: str, description: str) -> None:
    t = classify(shot)
    assert t.kind is TypeKind.COMPOSITE and t.label == label and t.description == description
    assert t.from_camera


def test_composite_beats_bracket_and_burst() -> None:
    shot = ShotInfo(composite=CompositeKind.HDR, drive=Drive.BRACKET, bracket_kind=BracketKind.AE, sequence=1)
    assert classify(shot).kind is TypeKind.COMPOSITE


@pytest.mark.parametrize(("kind", "label"), [(BracketKind.AE, "±EV"), (BracketKind.ISO, "ISO"),
                                             (BracketKind.WB, "WB"), (BracketKind.FOCUS, "FOCUS"),
                                             (BracketKind.UNKNOWN, "BKT")])
def test_bracket_frames(kind: BracketKind, label: str) -> None:
    t = classify(ShotInfo(drive=Drive.BRACKET, bracket_kind=kind, sequence=2))
    assert t.kind is TypeKind.SEQUENCE_FRAME and t.label == label and "frame 2" in t.description


def test_bursts_are_plain() -> None:
    t = classify(ShotInfo(drive=Drive.CONTINUOUS, sequence=7, evidence=("Fujifilm DriveMode = CH: burst",)))
    assert t.kind is TypeKind.PLAIN and t.label == ""


def test_stack_kind_names_the_frames() -> None:
    st = Stack("s", "/f", StackKind.FILM_BRACKET, ("a", "b", "c"), "b", StackOrigin.CAMERA)
    t = classify(ShotInfo(drive=Drive.BRACKET, bracket_kind=BracketKind.UNKNOWN, sequence=1), st)
    assert t.label == "FILM" and t.description == "Film simulation bracket · 3 frames" and t.from_camera
    pano = Stack("p", "/f", StackKind.PANORAMA, ("a", "b", "c"), "b", StackOrigin.SUGGESTED)
    t = classify(ShotInfo(drive=Drive.CONTINUOUS), pano)
    assert t.label == "PANO" and not t.from_camera and t.description == "Panorama (suggested) · 3 frames"
    assert stack_name(StackKind.EXPOSURE_BRACKET) == "Exposure bracket"


def test_composite_stack_keeps_the_result_type_on_its_cover() -> None:
    st = Stack("m", "/f", StackKind.COMPOSITE, ("a", "b", "c", "d", "r"), "r", StackOrigin.CAMERA)
    result = ShotInfo(composite=CompositeKind.MULTI, composite_frames=4, composite_mode="light")
    assert classify(result, st).label == "MULTI"
    source = classify(ShotInfo(), st)
    assert source.kind is TypeKind.SEQUENCE_FRAME and source.description == "Source frame of a composite · 5 frames"


def test_a_pair_takes_the_richer_file(tmp_path: Path) -> None:
    """FR-003: a JPG without maker note next to a RAF that has one."""
    folder = tmp_path / "f"
    folder.mkdir()
    plain = jpeg_with_exif(exif_tiff(make="FUJIFILM", model="X-T5", serial="1", capture_time=None, exif=exposure()))
    (folder / "DSCF0001.JPG").write_bytes(plain)
    marked = make_jpeg(tmp_path / "x.jpg", exif=exposure(), maker="fujifilm",
                       maker_tags=fuji(composite=128, composite_count=3)).read_bytes()
    make_raf(folder / "DSCF0001.RAF", marked)
    (item,) = scan_folder(folder)
    meta = read_metadata(item, folder)
    assert meta.shot is not None and classify(meta.shot).label == "HDR"
