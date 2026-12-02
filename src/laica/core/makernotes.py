"""Camera markings: EXIF and maker notes → ShotInfo (feature 004, research T1–T3).

A small pure-Python reader for the few tags this feature needs, the single place for maker
knowledge (FR-023, contracts/type-markings.md):

* ``tags_from_jpeg`` / ``tags_from_raf`` / ``tags_from_tiff`` / ``tags_from_cr3`` walk the TIFF
  structure (APP1 of a JPEG, the JPEG embedded in a RAF, a TIFF-based RAW, the CR3 CMT boxes),
  find the MakerNote (0x927C) at its absolute offset and parse it per maker:

  - Fujifilm: "FUJIFILM" + IFD offset; offsets relative to the note; little-endian.
  - Canon: plain IFD; offsets relative to the TIFF header.
  - Nikon (type 3): "Nikon\\0" + version + its own TIFF header; offsets relative to that.
  - Sony: "SONY DSC \\0\\0\\0" / "SONY CAM \\0\\0\\0" + IFD; offsets relative to the TIFF header.
  - OM System / Olympus: "OM SYSTEM\\0\\0\\0II" / "OLYMPUS\\0II" + version + IFD, offsets relative to
    the note; sub-IFDs CameraSettings (0x2020) and ImageProcessing (0x2040).
  - Panasonic: "Panasonic\\0\\0\\0" + IFD; offsets relative to the TIFF header.

* ``shot_info`` turns the tags into a ``ShotInfo`` with human-readable evidence.

Nothing here raises on bad data: unreadable parts are simply missing (spec edge case).
"""

from __future__ import annotations

import math
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from laica.core.models import BracketKind, CompositeKind, Drive, ShotInfo

READER_VERSION = 1

_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
_INT_FMT = {1: "B", 3: "H", 4: "I", 6: "b", 8: "h", 9: "i", 13: "I"}
_MAX_ENTRIES = 1000

MAKER_NOTE, EXIF_IFD = 0x927C, 0x8769


@dataclass
class RawTags:
    """Tag tables of one file: IFD0 + EXIF IFD, the maker note and its sub-IFDs."""

    exif: dict[int, Any] = field(default_factory=dict)
    maker: dict[int, Any] = field(default_factory=dict)
    maker_name: str | None = None
    sub: dict[int, dict[int, Any]] = field(default_factory=dict)
    has_maker_note: bool = False


# --------------------------------------------------------------------------------------------
# IFD parsing
# --------------------------------------------------------------------------------------------


def _decode(buf: bytes, bo: str, typ: int, count: int, pos: int) -> Any:
    size = _SIZES[typ] * count
    raw = buf[pos:pos + size]
    if len(raw) < size:
        return None
    if typ == 2:
        return raw.split(b"\0", 1)[0].decode("latin-1", "replace").strip()
    if typ == 7:
        return bytes(raw)
    if typ in (5, 10):
        fmt = bo + ("ii" if typ == 10 else "II") * count
        nums = struct.unpack(fmt, raw)
        vals = tuple((nums[i] / nums[i + 1]) if nums[i + 1] else None for i in range(0, len(nums), 2))
        return vals[0] if count == 1 else vals
    if typ in (11, 12):
        vals = struct.unpack(bo + ("f" if typ == 11 else "d") * count, raw)
        return vals[0] if count == 1 else vals
    vals = struct.unpack(bo + _INT_FMT[typ] * count, raw)
    return vals[0] if count == 1 else vals


def _read_ifd(buf: bytes, at: int, bo: str, origin: int,
              offsets: dict[int, int] | None = None) -> dict[int, Any]:
    """``{tag: value}`` of the IFD at ``at``; value offsets are relative to ``origin``.

    ``offsets`` (if given) receives the absolute position of each value (for the maker note and
    Olympus sub-IFDs).
    """
    out: dict[int, Any] = {}
    if at < 0 or at + 2 > len(buf):
        return out
    (count,) = struct.unpack_from(bo + "H", buf, at)
    if count > _MAX_ENTRIES:
        return out
    for i in range(count):
        p = at + 2 + 12 * i
        if p + 12 > len(buf):
            break
        tag, typ, n = struct.unpack_from(bo + "HHI", buf, p)
        if typ not in _SIZES or n == 0 or n > 1 << 20:
            continue
        size = _SIZES[typ] * n
        if size <= 4:
            pos = p + 8
        else:
            (rel,) = struct.unpack_from(bo + "I", buf, p + 8)
            pos = origin + rel
        if pos < 0 or pos + size > len(buf):
            continue
        try:
            value = _decode(buf, bo, typ, n, pos)
        except (struct.error, KeyError):
            continue
        if value is None:
            continue
        out[tag] = value
        if offsets is not None:
            offsets[tag] = pos
    return out


def _byte_order(buf: bytes, at: int = 0) -> str | None:
    head = buf[at:at + 2]
    return "<" if head == b"II" else ">" if head == b"MM" else None


# --------------------------------------------------------------------------------------------
# Containers
# --------------------------------------------------------------------------------------------


def tags_from_tiff(tiff: bytes) -> RawTags:
    """Tags of a TIFF-structured block (an EXIF APP1 payload or a TIFF-based RAW's start)."""
    try:
        return _tags_from_tiff(tiff)
    except Exception:  # noqa: BLE001 - never raise on bad data
        return RawTags()


def _tags_from_tiff(tiff: bytes) -> RawTags:
    raw = RawTags()
    bo = _byte_order(tiff)
    if bo is None or len(tiff) < 8:
        return raw
    (ifd0_at,) = struct.unpack_from(bo + "I", tiff, 4)
    raw.exif.update(_read_ifd(tiff, ifd0_at, bo, 0))
    exif_at = raw.exif.get(EXIF_IFD)
    offsets: dict[int, int] = {}
    if isinstance(exif_at, int):
        raw.exif.update(_read_ifd(tiff, exif_at, bo, 0, offsets))
    note = raw.exif.pop(MAKER_NOTE, None)
    if isinstance(note, bytes) and MAKER_NOTE in offsets:
        raw.has_maker_note = True
        _read_maker_note(raw, tiff, offsets[MAKER_NOTE], len(note), bo)
    return raw


def tags_from_jpeg(data: bytes) -> RawTags:
    """Tags of the APP1 'Exif' segment of a JPEG (other segments are skipped)."""
    try:
        if data[:2] != b"\xff\xd8":
            return RawTags()
        p = 2
        while p + 4 <= len(data):
            if data[p] != 0xFF:
                return RawTags()
            marker = data[p + 1]
            if marker in (0xD9, 0xDA):  # end of image / start of scan: no more metadata
                return RawTags()
            (length,) = struct.unpack_from(">H", data, p + 2)
            if marker == 0xE1 and data[p + 4:p + 10] == b"Exif\0\0":
                return tags_from_tiff(data[p + 10:p + 2 + length])
            p += 2 + length
    except Exception:  # noqa: BLE001
        pass
    return RawTags()


def raf_embedded_jpeg(data: bytes) -> bytes:
    """The JPEG a RAF embeds (offset and length at bytes 84–92 of its header)."""
    if not data.startswith(b"FUJIFILM") or len(data) < 92:
        return b""
    offset, length = struct.unpack_from(">II", data, 84)
    return data[offset:offset + length]


def tags_from_raf(data: bytes) -> RawTags:
    jpeg = raf_embedded_jpeg(data)
    return tags_from_jpeg(jpeg) if jpeg else RawTags()


def tags_from_cr3(cmt1: bytes, cmt2: bytes, cmt3: bytes) -> RawTags:
    """Tags of a Canon CR3: IFD0 (CMT1), EXIF (CMT2) and the maker notes (CMT3), each a TIFF."""
    raw = RawTags()
    try:
        for block in (cmt1, cmt2):
            bo = _byte_order(block)
            if bo is not None and len(block) >= 8:
                raw.exif.update(_read_ifd(block, struct.unpack_from(bo + "I", block, 4)[0], bo, 0))
        bo = _byte_order(cmt3)
        if bo is not None and len(cmt3) >= 8:
            raw.maker = _read_ifd(cmt3, struct.unpack_from(bo + "I", cmt3, 4)[0], bo, 0)
            raw.maker_name = "canon"
            raw.has_maker_note = True
    except Exception:  # noqa: BLE001
        pass
    return raw


def _read_maker_note(raw: RawTags, tiff: bytes, at: int, length: int, bo: str) -> None:
    note = tiff[at:at + length]
    make = str(raw.exif.get(0x010F, "")).lower()
    if note.startswith(b"FUJIFILM"):
        (rel,) = struct.unpack_from("<I", note, 8)
        raw.maker, raw.maker_name = _read_ifd(tiff, at + rel, "<", at), "fujifilm"
    elif note.startswith(b"Nikon\0"):
        base = at + 10
        nbo = _byte_order(tiff, base)
        if nbo is not None:
            (rel,) = struct.unpack_from(nbo + "I", tiff, base + 4)
            raw.maker, raw.maker_name = _read_ifd(tiff, base + rel, nbo, base), "nikon"
    elif note.startswith((b"SONY DSC \0\0\0", b"SONY CAM \0\0\0")):
        raw.maker, raw.maker_name = _read_ifd(tiff, at + 12, bo, 0), "sony"
    elif note.startswith((b"OLYMPUS\0", b"OM SYSTEM\0")):
        start = 16 if note.startswith(b"OM SYSTEM") else 12
        obo = _byte_order(note, start - 4) or "<"
        offsets: dict[int, int] = {}
        raw.maker = _read_ifd(tiff, at + start, obo, at, offsets)
        raw.maker_name = "olympus"
        for tag in (0x2010, 0x2020, 0x2030, 0x2040, 0x2050):
            value = raw.maker.get(tag)
            if isinstance(value, int):
                raw.sub[tag] = _read_ifd(tiff, at + value, obo, at)
            elif isinstance(value, bytes) and tag in offsets:
                raw.sub[tag] = _read_ifd(tiff, offsets[tag], obo, at)
    elif note.startswith(b"Panasonic\0"):
        raw.maker, raw.maker_name = _read_ifd(tiff, at + 12, bo, 0), "panasonic"
    elif make.startswith("canon"):
        raw.maker, raw.maker_name = _read_ifd(tiff, at, bo, 0), "canon"
    elif make.startswith("sony"):
        raw.maker, raw.maker_name = _read_ifd(tiff, at, bo, 0), "sony"


# --------------------------------------------------------------------------------------------
# ShotInfo
# --------------------------------------------------------------------------------------------


def _num(value: Any) -> float | None:
    if isinstance(value, tuple):
        value = value[0] if value else None
    if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(float(value)):
        return float(value)
    return None


def _int(value: Any) -> int | None:
    n = _num(value)
    return int(n) if n is not None else None


def _at(value: Any, index: int) -> int | None:
    """Element ``index`` of an array tag (Canon / Sony arrays), ``None`` if absent."""
    if isinstance(value, tuple) and 0 <= index < len(value):
        return _int(value[index])
    return None


@dataclass
class _Shot:
    """Mutable working copy, frozen into a ShotInfo at the end."""

    drive: Drive = Drive.SINGLE
    sequence: int | None = None
    bracket_kind: BracketKind = BracketKind.NONE
    bracket_value: float | None = None
    composite: CompositeKind = CompositeKind.NONE
    composite_frames: int | None = None
    composite_mode: str | None = None
    film_mode: int | None = None
    wb_bracket: int | None = None
    dynamic_range: int | None = None
    focus_distance: float | None = None
    evidence: list[str] = field(default_factory=list)

    def bracket(self, kind: BracketKind, sequence: int | None, why: str) -> None:
        self.drive, self.bracket_kind = Drive.BRACKET, kind
        if sequence is not None and sequence > 0:
            self.sequence = sequence
        self.evidence.append(why)

    def result(self, kind: CompositeKind, frames: int | None, why: str, mode: str | None = None) -> None:
        if self.composite is CompositeKind.NONE:
            self.composite = kind
            self.composite_frames = frames if frames and frames > 1 else None
            self.composite_mode = mode
        self.evidence.append(why)


_FUJI_COMPOSITE = {128: CompositeKind.HDR, 1024: CompositeKind.MULTI, 32: CompositeKind.PANORAMA,
                   2: CompositeKind.FOCUS_STACK, 1: CompositeKind.LOW_LIGHT}
_FUJI_PICTURE = {0x30: CompositeKind.HDR, 0x16: CompositeKind.PANORAMA, 0x18: CompositeKind.LOW_LIGHT,
                 0x19: CompositeKind.FOCUS_STACK}
_COMPOSITE_NAMES = {CompositeKind.HDR: "HDR", CompositeKind.MULTI: "multiple exposure",
                    CompositeKind.PANORAMA: "panorama", CompositeKind.FOCUS_STACK: "focus stack",
                    CompositeKind.LOW_LIGHT: "low-light stack", CompositeKind.PIXEL_SHIFT: "pixel shift",
                    CompositeKind.GENERAL: "composite"}
_MULTI_MODES = {1: "additive", 2: "average", 3: "light", 4: "dark"}
_DIRECTIONS = {1: "right", 2: "left", 3: "up", 4: "down"}


def _fujifilm(m: dict[int, Any], s: _Shot) -> None:
    cim = _int(m.get(0x1150))
    frames = _int(m.get(0x1151)) or _int(m.get(0x1032))
    pm = _int(m.get(0x1031))
    kind = _FUJI_COMPOSITE.get(cim or 0) or _FUJI_PICTURE.get(pm or -1)
    if kind is not None:
        mode = None
        if kind is CompositeKind.MULTI:
            mode = _MULTI_MODES.get(_int(m.get(0x1037)) or 0)
        elif kind is CompositeKind.PANORAMA:
            parts = [_DIRECTIONS.get(_int(m.get(0x1154)) or 0, ""),
                     f"{_int(m.get(0x1153))}°" if m.get(0x1153) else ""]
            mode = " ".join(p for p in parts if p) or None
        tag = f"CompositeImageMode = {cim}" if cim in _FUJI_COMPOSITE else f"PictureMode = 0x{pm:x}"
        count = f" ({frames} frames)" if frames and frames > 1 else ""
        s.result(kind, frames, f"Fujifilm {tag}: {_COMPOSITE_NAMES[kind]}{count}", mode)
    drive_mode = (_int(m.get(0x1103)) or 0) & 0xFF
    ab = _int(m.get(0x1100)) or 0
    seq = _int(m.get(0x1101))
    if drive_mode in (1, 2):
        s.drive = Drive.CONTINUOUS
        s.sequence = seq if seq else None
        s.evidence.append(f"Fujifilm DriveMode = {'CL' if drive_mode == 1 else 'CH'}: burst")
    elif ab == 6:
        s.bracket(BracketKind.PIXEL_SHIFT, seq, f"Fujifilm AutoBracketing = pixel shift ({_int(m.get(0x1105)) or '?'} shots)")
    elif ab in (1, 2):
        wbb = _int(m.get(0x1102))
        if ab == 2:
            kind_b = BracketKind.FLASH
        elif wbb:
            kind_b = BracketKind.WB
        else:
            kind_b = BracketKind.UNKNOWN
        s.bracket(kind_b, seq, f"Fujifilm AutoBracketing = {ab}, SequenceNumber = {seq}")
    s.wb_bracket = _int(m.get(0x1102)) or None
    s.film_mode = _int(m.get(0x1401))
    s.dynamic_range = _int(m.get(0x140B)) or _int(m.get(0x1403))


_CANON_HDR = {51, 84, 85, 93}
_CANON_BRACKET = {1: BracketKind.AE, 2: BracketKind.FLASH, 3: BracketKind.ISO, 4: BracketKind.WB}


def _canon(m: dict[int, Any], s: _Shot) -> None:
    cs, info, fi, pano = m.get(0x0001), m.get(0x0004), m.get(0x0093), m.get(0x0005)
    easy = _at(cs, 11)
    if easy in _CANON_HDR:
        s.result(CompositeKind.HDR, None, f"Canon EasyMode = {easy}: HDR")
    if _at(cs, 5) not in (None, 0):
        s.drive = Drive.CONTINUOUS
    mode = _at(fi, 3)
    if mode in _CANON_BRACKET:
        s.bracket(_CANON_BRACKET[mode], _at(fi, 5), f"Canon BracketMode = {mode}, shot {_at(fi, 5)}")
        value = fi[4] if isinstance(fi, tuple) and len(fi) > 4 else None
        s.bracket_value = _num(value)
    elif (aeb := _at(info, 16)) not in (None, 0):
        s.bracket(BracketKind.AE, aeb if aeb and aeb > 0 else None, f"Canon AutoExposureBracketing = {aeb}")
    if _at(cs, 50) == 1:
        s.bracket(BracketKind.FOCUS, _at(fi, 5), "Canon FocusBracketing = on")
    if isinstance(pano, tuple) and (frame := _at(pano, 2)):
        s.bracket(BracketKind.PANORAMA, frame, f"Canon Panorama frame {frame}")


def _nikon(m: dict[int, Any], s: _Shot) -> None:
    mode = _int(m.get(0x0089))
    if mode is not None:
        value = _num(m.get(0x0019))
        if mode & 0x10:
            s.bracket(BracketKind.AE, None, "Nikon ShootingMode: exposure bracketing")
            s.bracket_value = value
        elif mode & 0x40:
            s.bracket(BracketKind.WB, None, "Nikon ShootingMode: white balance bracketing")
        elif mode & 0x100:
            s.bracket(BracketKind.DR, None, "Nikon ShootingMode: Active D-Lighting bracketing")
        elif mode & 0x01:
            s.drive = Drive.CONTINUOUS
    hdr = m.get(0x0035)
    if isinstance(hdr, bytes) and len(hdr) > 4 and hdr[4] in (1, 48):
        s.result(CompositeKind.HDR, None, "Nikon HDRInfo: HDR on")


_SONY_RELEASE = {5: BracketKind.AE, 6: BracketKind.WB, 8: BracketKind.DR}


def _sony(m: dict[int, Any], s: _Shot) -> None:
    hdr = _int(m.get(0x200A))
    if hdr and hdr & 0xFFFF:
        s.result(CompositeKind.HDR, None, f"Sony HDR = 0x{hdr:x}")
    if _int(m.get(0x200B)) == 1:
        s.result(CompositeKind.LOW_LIGHT, None, "Sony MultiFrameNoiseReduction = on")
    if _int(m.get(0xB023)) in (18, 23) or _int(m.get(0xB041)) == 34:
        s.result(CompositeKind.PANORAMA, None, "Sony sweep panorama")
    release = _int(m.get(0xB049))
    seq = _int(m.get(0xB04A))
    if release in _SONY_RELEASE:
        s.bracket(_SONY_RELEASE[release], seq, f"Sony ReleaseMode = {release}, SequenceNumber = {seq}")
    elif release == 2:
        s.drive, s.sequence = Drive.CONTINUOUS, seq or None


def _olympus(m: dict[int, Any], sub: dict[int, dict[int, Any]], s: _Shot) -> None:
    stacked = sub.get(0x2020, {}).get(0x0804)
    if isinstance(stacked, tuple) and len(stacked) >= 2:
        a, b = _int(stacked[0]), _int(stacked[1])
        kind = None
        if (a, b) in ((5, 4), (6, 4)):
            kind = CompositeKind.HDR
        elif a == 9:
            kind = CompositeKind.FOCUS_STACK
        elif (a, b) in ((8, 8), (11, 12), (11, 16)):
            kind = CompositeKind.PIXEL_SHIFT
        elif a == 1:
            kind = CompositeKind.MULTI
        if kind is not None:
            s.result(kind, b if kind is not CompositeKind.PIXEL_SHIFT else None,
                     f"OM System StackedImage = {a} {b}: {_COMPOSITE_NAMES[kind]}")
    special = m.get(0x0200)
    if isinstance(special, tuple) and _at(special, 0) == 3:
        s.bracket(BracketKind.PANORAMA, _at(special, 1), "OM System SpecialMode = panorama")


_PANA_BURST = {2: BracketKind.AE, 3: BracketKind.FOCUS, 8: BracketKind.WB, 18: BracketKind.APERTURE}


def _panasonic(m: dict[int, Any], s: _Shot) -> None:
    merged = _int(m.get(0x0076))
    if (_int(m.get(0x009E)) or 0) != 0:
        s.result(CompositeKind.HDR, merged, "Panasonic HDR = on")
    if _int(m.get(0x00B4)) == 2:
        s.result(CompositeKind.MULTI, merged, "Panasonic MultiExposure = on")
    video_burst = _int(m.get(0x00BB))
    if video_burst == 0x408:
        s.result(CompositeKind.FOCUS_STACK, merged, "Panasonic focus stacking")
    elif video_burst == 0x1001:
        s.result(CompositeKind.PIXEL_SHIFT, None, "Panasonic high-resolution mode")
    if (_int(m.get(0x0093)) or 0) in (1, 2, 3, 4):
        s.result(CompositeKind.PANORAMA, None, "Panasonic sweep panorama")
    burst = _int(m.get(0x002A))
    seq = _int(m.get(0x002B))
    if burst in _PANA_BURST:
        s.bracket(_PANA_BURST[burst], seq, f"Panasonic BurstMode = {burst}, SequenceNumber = {seq}")
    elif burst in (1, 4):
        s.drive, s.sequence = Drive.CONTINUOUS, seq or None


_READERS: dict[str, Callable[[RawTags, _Shot], None]] = {
    "fujifilm": lambda r, s: _fujifilm(r.maker, s),
    "canon": lambda r, s: _canon(r.maker, s),
    "nikon": lambda r, s: _nikon(r.maker, s),
    "sony": lambda r, s: _sony(r.maker, s),
    "olympus": lambda r, s: _olympus(r.maker, r.sub, s),
    "panasonic": lambda r, s: _panasonic(r.maker, s),
}


def shot_info(raw: RawTags, signature: str = "") -> ShotInfo:
    """ShotInfo from the tags of one file (contracts/type-markings.md)."""
    e = raw.exif
    s = _Shot()
    reader = _READERS.get(raw.maker_name or "")
    if reader is not None:
        try:
            reader(raw, s)
        except Exception:  # noqa: BLE001 - an unexpected maker note: keep what was read
            s.evidence.append(f"{raw.maker_name} maker note not fully readable")
    composite_exif = _int(e.get(0xA460))
    if composite_exif in (2, 3):
        counts = e.get(0xA461)
        frames = _at(counts, 1) or _at(counts, 0) if isinstance(counts, tuple) else _int(counts)
        s.result(CompositeKind.GENERAL, frames,
                 f"EXIF CompositeImage = {composite_exif}" + (f" ({frames} frames)" if frames else ""))
    distance = _num(e.get(0x9206))
    iso = _int(e.get(0x8827)) or _int(e.get(0x8833))
    return ShotInfo(
        make=_str(e.get(0x010F)), model=_str(e.get(0x0110)), serial=_str(e.get(0xA431)),
        exposure_time=_num(e.get(0x829A)), f_number=_num(e.get(0x829D)), iso=iso,
        exposure_bias=_num(e.get(0x9204)), focal_length=_num(e.get(0x920A)),
        focus_distance=distance if distance and distance > 0 else s.focus_distance,
        drive=s.drive, sequence=s.sequence, bracket_kind=s.bracket_kind, bracket_value=s.bracket_value,
        composite=s.composite, composite_frames=s.composite_frames, composite_mode=s.composite_mode,
        film_mode=s.film_mode, wb_bracket=s.wb_bracket, dynamic_range=s.dynamic_range,
        evidence=tuple(s.evidence), signature=signature, reader_version=READER_VERSION,
    )


def _str(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None
