"""Capture time, orientation, full size and identity metadata (research R5), plus exposure data
for the information panel (feature 002, research H7).

Header-only reads:

* JPEG and TIFF-based RAWs (CR2, NEF, ARW, DNG, ORF, RW2, PEF): exifread.
* CR3: a small ISO-BMFF box reader extracts the TIFF-structured ``CMT1`` (IFD0), ``CMT2``
  (EXIF IFD) and ``CMT3`` (Canon maker notes) boxes.
* RAF: the EXIF of the embedded JPEG whose offset is in the RAF header.

``read_metadata`` never raises; without a capture time it falls back to the file's modification
time and sets ``is_fallback``.
"""

from __future__ import annotations

import io
import struct
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO

import exifread

from laica.core import makernotes
from laica.core.models import ExposureInfo, FileRole, ImageFile, Item, ItemMetadata

# Bytes read for the maker-note walker (feature 004): the EXIF APP1 segment is at most 64 KB and
# comes first in camera JPEGs; TIFF-based RAWs keep their IFDs and maker notes near the start.
_JPEG_PREFIX = 256 * 1024
_TIFF_PREFIX = 1024 * 1024

CANON_CR3_UUID = bytes.fromhex("85c0b687820f11e08111f4ce462b6a48")

# Tag ids
_MAKE, _MODEL, _ORIENTATION = 0x010F, 0x0110, 0x0112
_DT_ORIGINAL, _DT_DIGITIZED, _SUBSEC_ORIGINAL, _BODY_SERIAL = 36867, 36868, 37521, 42033
_EXIF_DATETIME_FORMAT = "%Y:%m:%d %H:%M:%S"
_LENS_MODEL, _FOCAL_LENGTH, _F_NUMBER, _EXPOSURE_TIME, _ISO, _EXPOSURE_BIAS = (
    0xA434, 0x920A, 0x829D, 0x829A, 0x8827, 0x9204,
)
_CANON_LENS_MODEL = 0x0095  # Canon maker notes (CMT3)


# --------------------------------------------------------------------------------------------
# Generic helpers
# --------------------------------------------------------------------------------------------


def _parse_exif_datetime(value: str | None, subsec: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip().rstrip("\0")
    if not text or text.startswith("0000"):
        return None
    try:
        dt = datetime.strptime(text[:19], _EXIF_DATETIME_FORMAT)
    except ValueError:
        return None
    if subsec:
        digits = "".join(ch for ch in subsec if ch.isdigit())[:6]
        if digits:
            dt = dt.replace(microsecond=int(digits.ljust(6, "0")))
    return dt


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().strip("\0").strip()
    return text or None


def _orientation(value: Any) -> int:
    try:
        v = int(str(value).split()[0]) if not isinstance(value, int) else value
    except (ValueError, IndexError):
        return 1
    return v if 1 <= v <= 8 else 1


# --------------------------------------------------------------------------------------------
# exifread-based reader (JPEG, TIFF-based RAW, embedded JPEGs)
# --------------------------------------------------------------------------------------------

_SERIAL_TAGS = (
    "EXIF BodySerialNumber", "MakerNote SerialNumber", "MakerNote InternalSerialNumber",
    "MakerNote BodySerialNumber", "Image BodySerialNumber",
)
_COUNT_TAGS = (
    "MakerNote ShutterCount", "MakerNote ImageNumber", "MakerNote FileNumber",
    "MakerNote ImageCount", "MakerNote ShutterCount2",
)


def _first(tags: dict[str, Any], names: tuple[str, ...]) -> str | None:
    for n in names:
        if n in tags:
            v = _clean(tags[n])
            if v:
                return v
    return None


def _exif_fields(fh: BinaryIO) -> dict[str, Any]:
    tags = exifread.process_file(fh, details=True, extract_thumbnail=False, debug=False)
    out: dict[str, Any] = {}
    dto = _first(tags, ("EXIF DateTimeOriginal", "Image DateTimeOriginal"))
    dtd = _first(tags, ("EXIF DateTimeDigitized", "Image DateTimeDigitized"))
    out["subsec"] = _first(tags, ("EXIF SubSecTimeOriginal", "EXIF SubSecTime"))
    out["capture_time"] = _parse_exif_datetime(dto, out["subsec"]) or _parse_exif_datetime(dtd, out["subsec"])
    out["make"] = _first(tags, ("Image Make",))
    out["model"] = _first(tags, ("Image Model",))
    out["body_serial"] = _first(tags, _SERIAL_TAGS)
    out["shutter_count"] = _first(tags, _COUNT_TAGS)
    orient = tags.get("Image Orientation")
    out["orientation"] = _orientation(orient.values[0]) if orient is not None and orient.values else 1
    return out


# --------------------------------------------------------------------------------------------
# Minimal TIFF IFD parser (for CR3 CMT boxes)
# --------------------------------------------------------------------------------------------

_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}


def _parse_tiff_ifd0(data: bytes) -> dict[int, Any]:
    """Return {tag: value} of IFD0 for ASCII, SHORT, LONG and (S)RATIONAL entries.

    Rationals are returned as ``(numerator, denominator)`` tuples (the first value only).
    """
    if len(data) < 8:
        return {}
    bo = "<" if data[:2] == b"II" else ">" if data[:2] == b"MM" else None
    if bo is None:
        return {}
    (off,) = struct.unpack_from(bo + "I", data, 4)
    if off + 2 > len(data):
        return {}
    (count,) = struct.unpack_from(bo + "H", data, off)
    result: dict[int, Any] = {}
    for i in range(count):
        p = off + 2 + 12 * i
        if p + 12 > len(data):
            break
        tag, typ, n = struct.unpack_from(bo + "HHI", data, p)
        size = _TYPE_SIZES.get(typ, 0) * n
        if size == 0:
            continue
        if size <= 4:
            raw = data[p + 8 : p + 8 + size]
        else:
            (voff,) = struct.unpack_from(bo + "I", data, p + 8)
            raw = data[voff : voff + size]
        if len(raw) < size:
            continue
        if typ == 2:
            result[tag] = raw.split(b"\0", 1)[0].decode("latin-1", "replace")
        elif typ == 3:
            vals = struct.unpack(bo + f"{n}H", raw)
            result[tag] = vals[0] if n == 1 else vals
        elif typ == 4:
            vals = struct.unpack(bo + f"{n}I", raw)
            result[tag] = vals[0] if n == 1 else vals
        elif typ in (5, 10):
            result[tag] = struct.unpack_from(bo + ("ii" if typ == 10 else "II"), raw, 0)
    return result


def _iter_boxes(data: bytes, start: int = 0, end: int | None = None) -> Iterator[tuple[bytes, int, int]]:
    """Yield (type, payload_start, payload_end) for ISO-BMFF boxes in data[start:end]."""
    end = len(data) if end is None else end
    p = start
    while p + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, p)
        header = 8
        if size == 1:
            if p + 16 > end:
                return
            (size,) = struct.unpack_from(">Q", data, p + 8)
            header = 16
        elif size == 0:
            size = end - p
        if size < header or p + size > end:
            return
        yield kind, p + header, p + size
        p += size


def _cr3_fields(path: Path) -> dict[str, Any]:
    # The metadata boxes are in 'moov', near the start; read a bounded prefix.
    with path.open("rb") as fh:
        data = fh.read(4 * 1024 * 1024)
    cmt: dict[bytes, dict[int, Any]] = {}
    blocks: dict[bytes, bytes] = {}
    for kind, s, e in _iter_boxes(data):
        if kind != b"moov":
            continue
        for k2, s2, e2 in _iter_boxes(data, s, e):
            if k2 == b"uuid" and data[s2 : s2 + 16] == CANON_CR3_UUID:
                for k3, s3, e3 in _iter_boxes(data, s2 + 16, e2):
                    if k3 in (b"CMT1", b"CMT2", b"CMT3"):
                        cmt[k3] = _parse_tiff_ifd0(data[s3:e3])
                        blocks[k3] = data[s3:e3]
    ifd0, exif, maker = cmt.get(b"CMT1", {}), cmt.get(b"CMT2", {}), cmt.get(b"CMT3", {})
    raw_tags = makernotes.tags_from_cr3(*(blocks.get(k, b"") for k in (b"CMT1", b"CMT2", b"CMT3")))
    subsec = _clean(exif.get(_SUBSEC_ORIGINAL))
    capture = _parse_exif_datetime(exif.get(_DT_ORIGINAL), subsec) or _parse_exif_datetime(
        exif.get(_DT_DIGITIZED), subsec
    )
    file_number = maker.get(0x0008)
    return {
        "capture_time": capture,
        "subsec": subsec,
        "make": _clean(ifd0.get(_MAKE)),
        "model": _clean(ifd0.get(_MODEL)),
        "body_serial": _clean(exif.get(_BODY_SERIAL)) or _clean(maker.get(0x000C)),
        "shutter_count": _clean(file_number),
        "orientation": _orientation(ifd0.get(_ORIENTATION, 1)),
        "raw_tags": raw_tags,
    }


def _raf_fields(path: Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        header = fh.read(92)
        if not header.startswith(b"FUJIFILM") or len(header) < 92:
            return {}
        offset, length = struct.unpack_from(">II", header, 84)
        fh.seek(offset)
        jpeg = fh.read(min(length, 8 * 1024 * 1024))
    fields = _exif_fields(io.BytesIO(jpeg))
    fields["raw_tags"] = makernotes.tags_from_jpeg(jpeg)
    return fields


def _fields_for(path: Path, role: FileRole) -> dict[str, Any]:
    ext = path.suffix.lower()
    if ext == ".cr3":
        return _cr3_fields(path)
    if ext == ".raf":
        return _raf_fields(path)
    with path.open("rb") as fh:
        fields = _exif_fields(fh)
        fh.seek(0)
        if role is FileRole.JPEG:
            fields["raw_tags"] = makernotes.tags_from_jpeg(fh.read(_JPEG_PREFIX))
        else:
            fields["raw_tags"] = makernotes.tags_from_tiff(fh.read(_TIFF_PREFIX))
    return fields


# --------------------------------------------------------------------------------------------
# Exposure data (feature 002, research H7)
# --------------------------------------------------------------------------------------------

_EXPOSURE_FIELDS = ("camera", "lens", "focal_length_mm", "f_number", "exposure_time_s", "iso", "exposure_bias_ev")


def _number(value: Any) -> float | None:
    """A float from an exifread ratio/int or a ``(num, den)`` tuple; None if not usable."""
    try:
        if isinstance(value, tuple):
            num, den = value
            return float(num) / float(den) if den else None
        if hasattr(value, "num") and hasattr(value, "den"):
            return float(value.num) / float(value.den) if value.den else None
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _camera(make: str | None, model: str | None) -> str | None:
    make, model = (make or "").strip(), (model or "").strip()
    if model.lower().startswith(make.lower()):
        return model or None
    return f"{make} {model}".strip() or None


def _tag_number(tags: dict[str, Any], *names: str) -> float | None:
    for n in names:
        tag = tags.get(n)
        if tag is not None and getattr(tag, "values", None):
            v = _number(tag.values[0])
            if v is not None:
                return v
    return None


def _exposure_from_exifread(fh: BinaryIO) -> dict[str, Any]:
    tags = exifread.process_file(fh, details=True, extract_thumbnail=False, debug=False)
    iso = _tag_number(tags, "EXIF ISOSpeedRatings", "EXIF PhotographicSensitivity")
    return {
        "camera": _camera(_first(tags, ("Image Make",)), _first(tags, ("Image Model",))),
        "lens": _first(tags, ("EXIF LensModel", "MakerNote LensModel", "MakerNote Lens")),
        "focal_length_mm": _tag_number(tags, "EXIF FocalLength"),
        "f_number": _tag_number(tags, "EXIF FNumber"),
        "exposure_time_s": _tag_number(tags, "EXIF ExposureTime"),
        "iso": int(iso) if iso else None,
        "exposure_bias_ev": _tag_number(tags, "EXIF ExposureBiasValue"),
    }


def _cr3_exposure(path: Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        data = fh.read(4 * 1024 * 1024)
    ifd0: dict[int, Any] = {}
    exif: dict[int, Any] = {}
    maker: dict[int, Any] = {}
    for kind, s, e in _iter_boxes(data):
        if kind != b"moov":
            continue
        for k2, s2, e2 in _iter_boxes(data, s, e):
            if k2 == b"uuid" and data[s2 : s2 + 16] == CANON_CR3_UUID:
                for k3, s3, e3 in _iter_boxes(data, s2 + 16, e2):
                    if k3 == b"CMT1":
                        ifd0 = _parse_tiff_ifd0(data[s3:e3])
                    elif k3 == b"CMT2":
                        exif = _parse_tiff_ifd0(data[s3:e3])
                    elif k3 == b"CMT3":
                        maker = _parse_tiff_ifd0(data[s3:e3])
    iso = exif.get(_ISO)
    if isinstance(iso, tuple):
        iso = iso[0]
    return {
        "camera": _camera(_clean(ifd0.get(_MAKE)), _clean(ifd0.get(_MODEL))),
        "lens": _clean(exif.get(_LENS_MODEL)) or _clean(maker.get(_CANON_LENS_MODEL)),
        "focal_length_mm": _number(exif[_FOCAL_LENGTH]) if _FOCAL_LENGTH in exif else None,
        "f_number": _number(exif[_F_NUMBER]) if _F_NUMBER in exif else None,
        "exposure_time_s": _number(exif[_EXPOSURE_TIME]) if _EXPOSURE_TIME in exif else None,
        "iso": int(iso) if isinstance(iso, int) and iso > 0 else None,
        "exposure_bias_ev": _number(exif[_EXPOSURE_BIAS]) if _EXPOSURE_BIAS in exif else None,
    }


def _exposure_for(path: Path) -> dict[str, Any]:
    ext = path.suffix.lower()
    if ext == ".cr3":
        return _cr3_exposure(path)
    if ext == ".raf":
        with path.open("rb") as fh:
            header = fh.read(92)
            if not header.startswith(b"FUJIFILM") or len(header) < 92:
                return {}
            offset, length = struct.unpack_from(">II", header, 84)
            fh.seek(offset)
            jpeg = fh.read(min(length, 8 * 1024 * 1024))
        return _exposure_from_exifread(io.BytesIO(jpeg))
    with path.open("rb") as fh:
        return _exposure_from_exifread(fh)


def read_exposure(item: Item, folder: Path) -> ExposureInfo:
    """Lens and exposure settings; the JPEG of a pair first, then the RAW. Never raises."""
    fields: dict[str, Any] = {}
    for f in _source_order(item):
        try:
            got = _exposure_for(folder / f.name)
        except Exception:  # noqa: BLE001 - corrupt or unreadable: try the next file
            continue
        for k in _EXPOSURE_FIELDS:
            if fields.get(k) is None and got.get(k) is not None:
                fields[k] = got[k]
        if all(fields.get(k) is not None for k in _EXPOSURE_FIELDS):
            break
    return ExposureInfo(**{k: fields.get(k) for k in _EXPOSURE_FIELDS})


def _shutter(t: float) -> str:
    if t >= 1:
        return f'{t:g}"'
    inverse = 1 / t
    if inverse >= 1.9 and abs(inverse - round(inverse)) < 0.05:
        return f"1/{round(inverse)} s"
    return f"{t:.1f} s"


def format_exposure(info: ExposureInfo) -> dict[str, str]:
    """Display strings for the information panel; "—" for missing values."""
    dash = "—"
    fl, fn, t, b = info.focal_length_mm, info.f_number, info.exposure_time_s, info.exposure_bias_ev
    return {
        "camera": info.camera or dash,
        "lens": info.lens or dash,
        "focal_length": f"{round(fl, 1):g} mm" if fl else dash,
        "aperture": f"f/{round(fn, 1):g}" if fn else dash,
        "shutter": _shutter(t) if t else dash,
        "iso": f"ISO {info.iso}" if info.iso else dash,
        "bias": dash if b is None else ("0 EV" if abs(b) < 0.05 else f"{b:+.1f} EV"),
    }


# --------------------------------------------------------------------------------------------
# Full size
# --------------------------------------------------------------------------------------------


def _raw_size(path: Path) -> tuple[int, int] | None:
    try:
        import rawpy

        with rawpy.imread(str(path)) as raw:
            s = raw.sizes
            return int(s.width), int(s.height)
    except Exception:  # noqa: BLE001 - any LibRaw failure means "unknown"
        return None


def _jpeg_size(path: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image

        with Image.open(path) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------------------------


def _source_order(item: Item) -> list[ImageFile]:
    # Pairs: the JPEG's EXIF first (research R5), then RAWs.
    return [*item.jpeg_files, *item.raw_files]


def _richer(a: makernotes.RawTags | None, b: makernotes.RawTags) -> makernotes.RawTags:
    """The file whose markings say more: a maker note beats plain EXIF (FR-003)."""
    if a is None or (a.maker_name is None and (b.maker_name is not None or not a.exif)):
        return b
    return a


def read_metadata(item: Item, folder: Path) -> ItemMetadata:
    fields: dict[str, Any] = {}
    tags: makernotes.RawTags | None = None
    for f in _source_order(item):
        try:
            got = _fields_for(folder / f.name, f.role)
        except Exception:  # noqa: BLE001 - corrupt or unreadable: try the next file
            continue
        raw = got.pop("raw_tags", None)
        if isinstance(raw, makernotes.RawTags):
            tags = _richer(tags, raw)
        for k, v in got.items():
            if fields.get(k) in (None, 1 if k == "orientation" else None) and v is not None:
                fields[k] = v
        # A pair whose JPEG lost its maker note (an edited export) is classified from the RAW (FR-003).
        if fields.get("capture_time") is not None and fields.get("make") and tags is not None and tags.has_maker_note:
            break
    orientation = int(fields.get("orientation") or 1)

    size: tuple[int, int] | None = None
    for raw in item.raw_files:
        size = _raw_size(folder / raw.name)
        if size:
            break
    if size is None:
        for jpg in item.jpeg_files:
            size = _jpeg_size(folder / jpg.name)
            if size:
                break
    width = height = None
    if size is not None:
        width, height = size
        if orientation in (5, 6, 7, 8):
            width, height = height, width

    capture_time: datetime | None = fields.get("capture_time")
    is_fallback = False
    if capture_time is None:
        is_fallback = True
        src = item.preview_source
        try:
            capture_time = datetime.fromtimestamp((folder / src.name).stat().st_mtime)
        except OSError:
            capture_time = datetime.fromtimestamp(src.mtime_ns / 1e9)

    return ItemMetadata(
        capture_time=capture_time,
        is_fallback=is_fallback,
        orientation=orientation,
        full_width=width,
        full_height=height,
        make=fields.get("make"),
        model=fields.get("model"),
        body_serial=fields.get("body_serial"),
        subsec=fields.get("subsec"),
        shutter_count=fields.get("shutter_count"),
        shot=makernotes.shot_info(tags or makernotes.RawTags(), signature=item.signature),
    )
