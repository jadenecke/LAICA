"""Image types: what kind of photo an item is (feature 004, data-model.md ImageType, T021).

``classify`` applies the rule order of contracts/type-markings.md to an item's ShotInfo: an
in-camera composite first, then a camera-marked bracket frame, then plain (bursts included,
FR-004). An item in a stack is named after its stack (the stack decides a Fujifilm bracket's
kind from what changes between its frames).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from laica.core.models import (
    BracketKind,
    CompositeKind,
    Drive,
    ShotInfo,
    Stack,
    StackKind,
    StackOrigin,
)


class TypeKind(StrEnum):
    PLAIN = "PLAIN"
    COMPOSITE = "COMPOSITE"
    SEQUENCE_FRAME = "SEQUENCE_FRAME"


@dataclass(frozen=True)
class ImageType:
    """data-model.md ImageType."""

    kind: TypeKind
    subtype: str  # CompositeKind / BracketKind / StackKind value, "" for plain
    label: str  # badge text, "" for plain
    description: str  # sidebar text
    from_camera: bool  # camera marking (vs. a suggestion or nothing)


PLAIN = ImageType(TypeKind.PLAIN, "", "", "Plain photo", False)

COMPOSITE_LABELS = {
    CompositeKind.HDR: "HDR", CompositeKind.MULTI: "MULTI", CompositeKind.PANORAMA: "PANO",
    CompositeKind.PIXEL_SHIFT: "PIXEL", CompositeKind.FOCUS_STACK: "STACK",
    CompositeKind.LOW_LIGHT: "STACK", CompositeKind.GENERAL: "COMP",
}
_COMPOSITE_TEXT = {
    CompositeKind.HDR: "In-camera HDR", CompositeKind.MULTI: "Multiple exposure",
    CompositeKind.PANORAMA: "Panorama", CompositeKind.PIXEL_SHIFT: "Pixel-shift result",
    CompositeKind.FOCUS_STACK: "In-camera focus stack", CompositeKind.LOW_LIGHT: "In-camera low-light stack",
    CompositeKind.GENERAL: "Composite",
}
BRACKET_LABELS = {
    BracketKind.AE: "±EV", BracketKind.ISO: "ISO", BracketKind.WB: "WB", BracketKind.FILM: "FILM",
    BracketKind.DR: "DR", BracketKind.FLASH: "FLASH", BracketKind.APERTURE: "F", BracketKind.FOCUS: "FOCUS",
    BracketKind.PANORAMA: "PANO", BracketKind.PIXEL_SHIFT: "PIXEL", BracketKind.UNKNOWN: "BKT",
    BracketKind.NONE: "BKT",
}
_BRACKET_TEXT = {
    BracketKind.AE: "Exposure bracket", BracketKind.ISO: "ISO bracket", BracketKind.WB: "White balance bracket",
    BracketKind.FILM: "Film simulation bracket", BracketKind.DR: "Dynamic range bracket",
    BracketKind.FLASH: "Flash bracket", BracketKind.APERTURE: "Aperture bracket",
    BracketKind.FOCUS: "Focus bracket", BracketKind.PANORAMA: "Panorama", BracketKind.PIXEL_SHIFT: "Pixel shift",
    BracketKind.UNKNOWN: "Bracket", BracketKind.NONE: "Bracket",
}
STACK_LABELS = {
    StackKind.EXPOSURE_BRACKET: "±EV", StackKind.ISO_BRACKET: "ISO", StackKind.WB_BRACKET: "WB",
    StackKind.FILM_BRACKET: "FILM", StackKind.DR_BRACKET: "DR", StackKind.FLASH_BRACKET: "FLASH",
    StackKind.APERTURE_BRACKET: "F", StackKind.FOCUS_BRACKET: "FOCUS", StackKind.PIXEL_SHIFT: "PIXEL",
    StackKind.PANORAMA: "PANO", StackKind.COMPOSITE: "COMP", StackKind.MIXED: "STACK",
}
_STACK_NAMES = {
    StackKind.EXPOSURE_BRACKET: "Exposure bracket", StackKind.ISO_BRACKET: "ISO bracket",
    StackKind.WB_BRACKET: "White balance bracket", StackKind.FILM_BRACKET: "Film simulation bracket",
    StackKind.DR_BRACKET: "Dynamic range bracket", StackKind.FLASH_BRACKET: "Flash bracket",
    StackKind.APERTURE_BRACKET: "Aperture bracket", StackKind.FOCUS_BRACKET: "Focus bracket",
    StackKind.PIXEL_SHIFT: "Pixel shift", StackKind.PANORAMA: "Panorama", StackKind.COMPOSITE: "Composite",
    StackKind.MIXED: "Stack",
}


def stack_name(kind: StackKind, result: ShotInfo | None = None) -> str:
    """Human name of a stack kind ("Exposure bracket"); a composite stack is named after its
    result ("Multiple exposure", "HDR") when the result's shot is given."""
    if kind is StackKind.COMPOSITE and result is not None and result.composite is not CompositeKind.NONE:
        return "HDR" if result.composite is CompositeKind.HDR else _COMPOSITE_TEXT[result.composite]
    return _STACK_NAMES[kind]


def _frames(n: int | None) -> str:
    return f" · {n} frames" if n and n > 1 else ""


def _composite(shot: ShotInfo) -> ImageType:
    text = _COMPOSITE_TEXT[shot.composite]
    if shot.composite is CompositeKind.MULTI and shot.composite_mode:
        text += f" ({shot.composite_mode})"
    return ImageType(TypeKind.COMPOSITE, shot.composite.value, COMPOSITE_LABELS[shot.composite],
                     text + _frames(shot.composite_frames), True)


def classify(shot: ShotInfo | None, stack: Stack | None = None) -> ImageType:
    """The item's type; ``stack`` is the stack the item belongs to, if any."""
    if shot is not None and shot.composite is not CompositeKind.NONE:
        return _composite(shot)
    if stack is not None:
        camera = stack.origin is StackOrigin.CAMERA
        n = len(stack.members)
        if stack.kind is StackKind.COMPOSITE:
            return ImageType(TypeKind.SEQUENCE_FRAME, stack.kind.value, STACK_LABELS[stack.kind],
                             f"Source frame of a composite{_frames(n)}", camera)
        suggested = " (suggested)" if stack.origin is StackOrigin.SUGGESTED else ""
        return ImageType(TypeKind.SEQUENCE_FRAME, stack.kind.value, STACK_LABELS[stack.kind],
                         f"{_STACK_NAMES[stack.kind]}{suggested}{_frames(n)}", camera)
    if shot is not None and shot.drive is Drive.BRACKET:
        kind = shot.bracket_kind
        frame = f" frame {shot.sequence}" if shot.sequence else " frame"
        return ImageType(TypeKind.SEQUENCE_FRAME, kind.value, BRACKET_LABELS[kind],
                         _BRACKET_TEXT[kind] + frame, True)
    return PLAIN
