"""Expected results for the user's sample folders (feature 004 quickstart.md reference list).

The folders are not committed (testdata/ is gitignored); tests using them are opt-in. Keys are
the scanner's base keys (lower-case stem, e.g. ``dscf0400``).
"""

from __future__ import annotations

from dataclasses import dataclass

from laica.core.models import StackKind, StackOrigin


def keys(first: int, last: int) -> tuple[str, ...]:
    return tuple(f"dscf{n:04d}" for n in range(first, last + 1))


@dataclass(frozen=True)
class ExpectedStack:
    kind: StackKind
    origin: StackOrigin
    members: tuple[str, ...]
    cover: str | None = None  # None: not checked


def _brackets(kind: StackKind, first: int, size: int, count: int, cover_at: int | None) -> list[ExpectedStack]:
    out = []
    for i in range(count):
        members = keys(first + i * size, first + (i + 1) * size - 1)
        out.append(ExpectedStack(kind, StackOrigin.CAMERA, members,
                                 members[cover_at] if cover_at is not None else None))
    return out


#: testdata/mixed (X-T5, 224 photos): 21 stacks with 185 frames, 39 single photos.
MIXED_STACKS: list[ExpectedStack] = [
    ExpectedStack(StackKind.EXPOSURE_BRACKET, StackOrigin.CAMERA, keys(400, 408), "dscf0400"),
    *_brackets(StackKind.ISO_BRACKET, 409, 3, 4, 0),
    *_brackets(StackKind.FILM_BRACKET, 421, 3, 6, 1),
    *_brackets(StackKind.WB_BRACKET, 439, 3, 3, 1),
    ExpectedStack(StackKind.DR_BRACKET, StackOrigin.CAMERA, keys(448, 450), "dscf0449"),
    ExpectedStack(StackKind.FOCUS_BRACKET, StackOrigin.CAMERA, keys(451, 475)),
    ExpectedStack(StackKind.FOCUS_BRACKET, StackOrigin.CAMERA, keys(476, 501)),
    ExpectedStack(StackKind.FOCUS_BRACKET, StackOrigin.CAMERA, keys(502, 531)),
    ExpectedStack(StackKind.FOCUS_BRACKET, StackOrigin.CAMERA, keys(532, 542)),
    ExpectedStack(StackKind.FOCUS_BRACKET, StackOrigin.CAMERA, keys(543, 553)),
    ExpectedStack(StackKind.PANORAMA, StackOrigin.SUGGESTED, keys(554, 584)),
]

#: Labels of single photos (not in a stack) in testdata/mixed: "" = plain.
MIXED_SINGLES: dict[str, str] = {
    **dict.fromkeys(keys(363, 366), ""),
    **dict.fromkeys(keys(367, 369), "HDR"),
    **dict.fromkeys(keys(370, 399), ""),
    "dscf0585": "PANO",
    "dscf0586": "PANO",
}

MERGE_STACK = ExpectedStack(StackKind.COMPOSITE, StackOrigin.CAMERA,
                            ("dscf9984", "dscf9985", "dscf9986", "dscf9987", "dscf9988"), "dscf9988")
