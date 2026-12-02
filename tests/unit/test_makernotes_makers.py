"""Other makers (T015, SC-002): one generated file per row of contracts/type-markings.md for
Canon, Nikon, Sony, OM System / Olympus, Panasonic and the EXIF composite field.
"""

from __future__ import annotations

from typing import Any

import pytest

from laica.core.makernotes import shot_info, tags_from_jpeg, tags_from_tiff
from laica.core.models import BracketKind, CompositeKind, Drive, ShotInfo
from tests.helpers.makernotes import (
    IFD,
    LONG,
    SHORT,
    SRATIONAL,
    UNDEFINED,
    exif_tiff,
    exposure,
    jpeg_with_exif,
)

MAKES = {"canon": "Canon", "nikon": "NIKON CORPORATION", "sony": "SONY", "olympus": "OLYMPUS CORPORATION",
         "omsystem": "OM Digital Solutions", "panasonic": "Panasonic"}


def shot(maker: str, tags: dict[int, tuple[int, Any]], bo: str = "<") -> ShotInfo:
    tiff = exif_tiff(make=MAKES[maker], model="M", serial="1", capture_time=None, exif=exposure(),
                     maker=maker, maker_tags=tags, bo=bo)
    return shot_info(tags_from_jpeg(jpeg_with_exif(tiff)))


def arr(n: int, **at: int) -> tuple[int, tuple[int, ...]]:
    """A SHORT array of ``n`` zeros with ``i<index>=value`` set."""
    values = [0] * n
    for k, v in at.items():
        values[int(k[1:])] = v & 0xFFFF
    return SHORT, tuple(values)


# -- Canon ----------------------------------------------------------------------------------


@pytest.mark.parametrize("easy", [51, 84, 85, 93])
@pytest.mark.parametrize("bo", ["<", ">"])
def test_canon_hdr(easy: int, bo: str) -> None:
    s = shot("canon", {0x0001: arr(60, i11=easy)}, bo)
    assert s.composite is CompositeKind.HDR


def test_canon_focus_bracket() -> None:
    s = shot("canon", {0x0001: arr(60, i50=1), 0x0093: arr(10, i5=4)})
    assert s.drive is Drive.BRACKET and s.bracket_kind is BracketKind.FOCUS and s.sequence == 4


def test_canon_aeb_from_shot_info() -> None:
    s = shot("canon", {0x0004: arr(30, i16=2)})
    assert s.bracket_kind is BracketKind.AE and s.sequence == 2


@pytest.mark.parametrize(("mode", "kind"), [(1, BracketKind.AE), (2, BracketKind.FLASH),
                                            (3, BracketKind.ISO), (4, BracketKind.WB)])
def test_canon_bracket_mode(mode: int, kind: BracketKind) -> None:
    s = shot("canon", {0x0093: arr(10, i3=mode, i5=3)})
    assert s.bracket_kind is kind and s.sequence == 3 and s.drive is Drive.BRACKET


def test_canon_panorama_frame() -> None:
    s = shot("canon", {0x0005: arr(8, i2=2, i5=0)})
    assert s.bracket_kind is BracketKind.PANORAMA and s.sequence == 2


def test_canon_continuous_is_plain() -> None:
    s = shot("canon", {0x0001: arr(60, i5=1)})
    assert s.drive is Drive.CONTINUOUS and s.bracket_kind is BracketKind.NONE


# -- Nikon ----------------------------------------------------------------------------------


@pytest.mark.parametrize(("bits", "kind"), [(0x11, BracketKind.AE), (0x41, BracketKind.WB),
                                            (0x101, BracketKind.DR)])
def test_nikon_brackets(bits: int, kind: BracketKind) -> None:
    s = shot("nikon", {0x0089: (SHORT, (bits,)), 0x0019: (SRATIONAL, ((-2, 3),))})
    assert s.drive is Drive.BRACKET and s.bracket_kind is kind
    if kind is BracketKind.AE:
        assert s.bracket_value == pytest.approx(-2 / 3)


def test_nikon_continuous_is_plain() -> None:
    assert shot("nikon", {0x0089: (SHORT, (1,))}).drive is Drive.CONTINUOUS


@pytest.mark.parametrize("hdr", [1, 48])
def test_nikon_hdr(hdr: int) -> None:
    s = shot("nikon", {0x0035: (UNDEFINED, b"0100" + bytes([hdr, 2, 0, 0]))})
    assert s.composite is CompositeKind.HDR


# -- Sony -----------------------------------------------------------------------------------


@pytest.mark.parametrize("value", [0x10001, 0x20005, 0x30010])
def test_sony_hdr(value: int) -> None:
    assert shot("sony", {0x200A: (LONG, (value,))}).composite is CompositeKind.HDR


@pytest.mark.parametrize(("release", "kind"), [(5, BracketKind.AE), (6, BracketKind.WB), (8, BracketKind.DR)])
def test_sony_brackets(release: int, kind: BracketKind) -> None:
    s = shot("sony", {0xB049: (SHORT, (release,)), 0xB04A: (SHORT, (2,))})
    assert s.bracket_kind is kind and s.sequence == 2


def test_sony_continuous_is_plain() -> None:
    s = shot("sony", {0xB049: (SHORT, (2,)), 0xB04A: (SHORT, (7,))})
    assert s.drive is Drive.CONTINUOUS and s.bracket_kind is BracketKind.NONE


@pytest.mark.parametrize("tags", [{0xB023: (SHORT, (18,))}, {0xB023: (SHORT, (23,))}, {0xB041: (SHORT, (34,))}])
def test_sony_sweep_panorama(tags: dict[int, tuple[int, Any]]) -> None:
    assert shot("sony", tags).composite is CompositeKind.PANORAMA


def test_sony_multi_frame_noise_reduction() -> None:
    assert shot("sony", {0x200B: (LONG, (1,))}).composite is CompositeKind.LOW_LIGHT


# -- OM System / Olympus --------------------------------------------------------------------


@pytest.mark.parametrize("maker", ["olympus", "omsystem"])
@pytest.mark.parametrize(("value", "kind"), [((5, 4), CompositeKind.HDR), ((6, 4), CompositeKind.HDR),
                                             ((9, 8), CompositeKind.FOCUS_STACK),
                                             ((8, 8), CompositeKind.PIXEL_SHIFT),
                                             ((11, 12), CompositeKind.PIXEL_SHIFT),
                                             ((11, 16), CompositeKind.PIXEL_SHIFT),
                                             ((1, 3), CompositeKind.MULTI)])
def test_om_stacked_image(maker: str, value: tuple[int, int], kind: CompositeKind) -> None:
    s = shot(maker, {0x2020: (IFD, {0x0804: (LONG, value)})})
    assert s.composite is kind


def test_om_panorama_frame() -> None:
    s = shot("omsystem", {0x0200: (LONG, (3, 2, 0))})
    assert s.bracket_kind is BracketKind.PANORAMA and s.sequence == 2


# -- Panasonic ------------------------------------------------------------------------------


@pytest.mark.parametrize(("burst", "kind"), [(2, BracketKind.AE), (3, BracketKind.FOCUS),
                                             (8, BracketKind.WB), (18, BracketKind.APERTURE)])
def test_panasonic_brackets(burst: int, kind: BracketKind) -> None:
    s = shot("panasonic", {0x002A: (SHORT, (burst,)), 0x002B: (LONG, (3,)), 0x0045: (SHORT, (1,))})
    assert s.drive is Drive.BRACKET and s.bracket_kind is kind and s.sequence == 3


@pytest.mark.parametrize("burst", [1, 4])
def test_panasonic_burst_is_plain(burst: int) -> None:
    assert shot("panasonic", {0x002A: (SHORT, (burst,))}).drive is Drive.CONTINUOUS


def test_panasonic_composites() -> None:
    hdr = shot("panasonic", {0x009E: (SHORT, (1,)), 0x0076: (SHORT, (3,))})
    assert hdr.composite is CompositeKind.HDR and hdr.composite_frames == 3
    assert shot("panasonic", {0x00B4: (SHORT, (2,))}).composite is CompositeKind.MULTI
    assert shot("panasonic", {0x00BB: (LONG, (0x408,))}).composite is CompositeKind.FOCUS_STACK
    assert shot("panasonic", {0x00BB: (LONG, (0x1001,))}).composite is CompositeKind.PIXEL_SHIFT
    assert shot("panasonic", {0x0093: (SHORT, (2,))}).composite is CompositeKind.PANORAMA


# -- EXIF (any maker) -----------------------------------------------------------------------


@pytest.mark.parametrize("value", [2, 3])
def test_exif_composite_image(value: int) -> None:
    tiff = exif_tiff(make="Leica", model="Q3", serial=None, capture_time=None,
                     exif={0xA460: (SHORT, (value,)), 0xA461: (SHORT, (5, 5))})
    s = shot_info(tags_from_tiff(tiff))
    assert s.composite is CompositeKind.GENERAL and s.composite_frames == 5


def test_exif_not_composite_and_unknown_maker_are_plain() -> None:
    tiff = exif_tiff(make="Leica", model="Q3", serial=None, capture_time=None,
                     exif={0xA460: (SHORT, (1,))})
    s = shot_info(tags_from_tiff(tiff))
    assert s.composite is CompositeKind.NONE and s.drive is Drive.SINGLE and s.evidence == ()
