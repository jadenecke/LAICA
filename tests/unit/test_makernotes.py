"""Maker-note reading (feature 004): the TIFF / maker-note walker (T006) and the Fujifilm reader
(T014), on generated files whose layout follows the makers' documented formats (research T12).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.core import makernotes
from laica.core.makernotes import shot_info, tags_from_jpeg, tags_from_raf, tags_from_tiff
from laica.core.models import BracketKind, CompositeKind, Drive
from tests.helpers.makernotes import (
    LONG,
    SHORT,
    exif_tiff,
    exposure,
    fuji,
    jpeg_with_exif,
    make_jpeg,
    make_raf,
)

# --------------------------------------------------------------------------------------------
# Walker (T006)
# --------------------------------------------------------------------------------------------


def _fuji_jpeg(tmp_path: Path, **tags: int | tuple[int, ...]) -> bytes:
    return make_jpeg(tmp_path / "a.jpg", exif=exposure(), maker="fujifilm",
                     maker_tags=fuji(**tags)).read_bytes()


def test_finds_the_maker_note_in_a_jpeg(tmp_path: Path) -> None:
    raw = tags_from_jpeg(_fuji_jpeg(tmp_path, composite=128, composite_count=3))
    assert raw.maker_name == "fujifilm"
    assert raw.maker[0x1150] == 128 and raw.maker[0x1151] == 3
    assert raw.exif[0x010F] == "FUJIFILM"
    assert raw.exif[0x829A] == pytest.approx(1 / 125)
    assert raw.exif[0x9204] == pytest.approx(1 / 3)


def test_finds_the_maker_note_in_the_jpeg_embedded_in_a_raf(tmp_path: Path) -> None:
    raf = make_raf(tmp_path / "a.RAF", _fuji_jpeg(tmp_path, picture_mode=0x30))
    raw = tags_from_raf(raf.read_bytes())
    assert raw.maker_name == "fujifilm" and raw.maker[0x1031] == 0x30


def test_reads_the_exif_composite_fields(tmp_path: Path) -> None:
    data = make_jpeg(tmp_path / "a.jpg", make="Leica", model="Q3", maker=None,
                     exif={0xA460: (SHORT, (2,)), 0xA461: (SHORT, (3, 3))}).read_bytes()
    raw = tags_from_jpeg(data)
    assert raw.maker_name is None
    assert raw.exif[0xA460] == 2 and raw.exif[0xA461] == (3, 3)


@pytest.mark.parametrize("bo", ["<", ">"])
def test_both_byte_orders(bo: str) -> None:
    tiff = exif_tiff(make="Canon", model="EOS R5", serial="9", capture_time=None, exif=exposure(),
                     maker="canon", maker_tags={0x0001: (SHORT, tuple(range(60)))}, bo=bo)
    raw = tags_from_tiff(tiff)
    assert raw.maker_name == "canon"
    assert raw.maker[0x0001][11] == 11
    assert raw.exif[0x8827] == 2500


@pytest.mark.parametrize(("maker", "make", "name"), [
    ("nikon", "NIKON CORPORATION", "nikon"),
    ("sony", "SONY", "sony"),
    ("olympus", "OLYMPUS CORPORATION", "olympus"),
    ("omsystem", "OM Digital Solutions", "olympus"),
    ("panasonic", "Panasonic", "panasonic"),
])
def test_every_maker_layout_is_recognised(maker: str, make: str, name: str) -> None:
    tags = {0x0089 if maker == "nikon" else 0x0002: (LONG, (77,))}
    tiff = exif_tiff(make=make, model="M", serial=None, capture_time=None, maker=maker, maker_tags=tags)
    raw = tags_from_tiff(tiff)
    assert raw.maker_name == name
    assert 77 in raw.maker.values()


def test_olympus_sub_ifds_are_followed() -> None:
    from tests.helpers.makernotes import IFD

    tags = {0x2020: (IFD, {0x0804: (LONG, (5, 4))})}
    tiff = exif_tiff(make="OM Digital Solutions", model="OM-1", serial=None, capture_time=None,
                     maker="omsystem", maker_tags=tags)
    raw = tags_from_tiff(tiff)
    assert raw.sub[0x2020][0x0804] == (5, 4)


def test_bad_data_never_raises(tmp_path: Path) -> None:
    good = _fuji_jpeg(tmp_path, composite=128)
    for data in (b"", b"\xff\xd8garbage", good[: len(good) // 3], good[:200], bytes(5000)):
        raw = tags_from_jpeg(data)
        assert raw.maker_name in (None, "fujifilm")
    assert tags_from_raf(b"FUJIFILM" + bytes(100)).maker == {}
    assert tags_from_tiff(b"II*\0\xff\xff\xff\xff").exif == {}
    # An unknown maker note is ignored; the standard EXIF is still read.
    tiff = exif_tiff(make="Leica", model="M11", serial=None, capture_time=None, exif=exposure(),
                     maker="canon", maker_tags={0x0001: (SHORT, (1,))})
    data = jpeg_with_exif(tiff.replace(b"Canon", b"Leica"))
    raw = tags_from_jpeg(data)
    assert raw.exif[0x8827] == 2500


def test_metadata_reads_each_file_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from laica.core.metadata import read_metadata
    from laica.core.scanner import scan_folder

    folder = tmp_path / "f"
    folder.mkdir()
    jpg = _fuji_jpeg(tmp_path, composite=128, composite_count=3)
    (folder / "DSCF0001.JPG").write_bytes(jpg)
    make_raf(folder / "DSCF0001.RAF", jpg)
    opened: list[str] = []
    real_open = Path.open

    def counting_open(self: Path, *a: object, **k: object):  # type: ignore[no-untyped-def]
        opened.append(self.name)
        return real_open(self, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "open", counting_open)
    (item,) = scan_folder(folder)
    meta = read_metadata(item, folder)
    assert meta.shot is not None and meta.shot.composite is CompositeKind.HDR
    assert len(opened) == len(set(opened)), opened


# --------------------------------------------------------------------------------------------
# Fujifilm reader (T014, contracts/type-markings.md)
# --------------------------------------------------------------------------------------------


def _shot(tmp_path: Path, **tags: int | tuple[int, ...]):  # type: ignore[no-untyped-def]
    return shot_info(tags_from_jpeg(_fuji_jpeg(tmp_path, **tags)), signature="sig")


def test_fuji_hdr(tmp_path: Path) -> None:
    s = _shot(tmp_path, picture_mode=0x30, composite=128, composite_count=3, composite_count2=3)
    assert s.composite is CompositeKind.HDR and s.composite_frames == 3
    assert s.drive is Drive.SINGLE
    assert any("HDR" in e for e in s.evidence)
    assert s.signature == "sig" and s.reader_version == makernotes.READER_VERSION
    assert s.make == "FUJIFILM" and s.exposure_time == pytest.approx(1 / 125) and s.iso == 2500
    assert s.focal_length == pytest.approx(30.0) and s.f_number == pytest.approx(1.8)


@pytest.mark.parametrize(("mode", "name"), [(1, "additive"), (2, "average"), (3, "light"), (4, "dark")])
def test_fuji_multiple_exposure(tmp_path: Path, mode: int, name: str) -> None:
    s = _shot(tmp_path, exposure_count=4, composite=1024, composite_count=4, multiple_exposure=mode)
    assert s.composite is CompositeKind.MULTI and s.composite_frames == 4 and s.composite_mode == name


def test_fuji_panorama(tmp_path: Path) -> None:
    s = _shot(tmp_path, picture_mode=0x16, composite=32, composite_count=20, panorama_angle=120,
              panorama_direction=4)
    assert s.composite is CompositeKind.PANORAMA and s.composite_frames == 20
    assert s.composite_mode is not None and "120" in s.composite_mode and "down" in s.composite_mode


@pytest.mark.parametrize(("value", "kind"), [(2, CompositeKind.FOCUS_STACK), (1, CompositeKind.LOW_LIGHT)])
def test_fuji_pro_modes(tmp_path: Path, value: int, kind: CompositeKind) -> None:
    assert _shot(tmp_path, composite=value, composite_count=8).composite is kind


@pytest.mark.parametrize(("mode", "kind"), [(0x30, CompositeKind.HDR), (0x16, CompositeKind.PANORAMA),
                                            (0x18, CompositeKind.LOW_LIGHT), (0x19, CompositeKind.FOCUS_STACK)])
def test_fuji_picture_mode_fallback(tmp_path: Path, mode: int, kind: CompositeKind) -> None:
    assert _shot(tmp_path, picture_mode=mode).composite is kind


def test_fuji_plain_photo(tmp_path: Path) -> None:
    s = _shot(tmp_path, picture_mode=0x300, auto_bracketing=0, sequence=0, drive=0)
    assert s.composite is CompositeKind.NONE and s.drive is Drive.SINGLE
    assert s.sequence is None and s.bracket_kind is BracketKind.NONE


@pytest.mark.parametrize(("ab", "drive"), [(1, 0x05010301), (1, 0x0F010302), (2, 0x0F020302)])
def test_fuji_bursts_are_continuous_not_brackets(tmp_path: Path, ab: int, drive: int) -> None:
    s = _shot(tmp_path, auto_bracketing=ab, sequence=3, drive=drive)
    assert s.drive is Drive.CONTINUOUS and s.sequence == 3
    assert s.bracket_kind is BracketKind.NONE


def test_fuji_bracket_frame_kind_left_open(tmp_path: Path) -> None:
    s = _shot(tmp_path, auto_bracketing=1, sequence=2, drive=0, film_mode=0x200, auto_dr=200)
    assert s.drive is Drive.BRACKET and s.sequence == 2
    assert s.bracket_kind is BracketKind.UNKNOWN  # decided from the frames (stacks)
    assert s.film_mode == 0x200 and s.dynamic_range == 200


def test_fuji_wb_flash_and_pixel_shift(tmp_path: Path) -> None:
    assert _shot(tmp_path, auto_bracketing=1, sequence=1, drive=0, wb_bracketing=767).bracket_kind is BracketKind.WB
    assert _shot(tmp_path, auto_bracketing=1, sequence=1, drive=0, wb_bracketing=767).wb_bracket == 767
    assert _shot(tmp_path, auto_bracketing=2, sequence=1, drive=0).bracket_kind is BracketKind.FLASH
    ps = _shot(tmp_path, auto_bracketing=6, sequence=4, drive=0, pixel_shift_shots=16)
    assert ps.drive is Drive.BRACKET and ps.bracket_kind is BracketKind.PIXEL_SHIFT


def test_fuji_dynamic_range_falls_back_to_development_dr(tmp_path: Path) -> None:
    assert _shot(tmp_path, dr=100).dynamic_range == 100
    assert _shot(tmp_path, dr=100, auto_dr=400).dynamic_range == 400
