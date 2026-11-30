"""Synthetic RAW fixtures for tests (research R11).

Real camera samples are large and would need Git LFS. Instead, tests generate small files at
run time:

* ``make_dng``: a valid DNG (TIFF/EP) with a Bayer CFA image, an embedded JPEG preview and an
  EXIF IFD. LibRaw (rawpy) reads it, so preview extraction, full size and full RAW processing
  can be tested.
* ``make_cr3``: an ISO-BMFF file shaped like a Canon CR3. It holds the ``uuid``/``CMT1``–``CMT3``
  boxes with TIFF-structured metadata and a ``PRVW`` JPEG, enough to test our own CR3 metadata
  reader.
* ``make_raf``: a Fujifilm RAF header pointing to an embedded JPEG that carries EXIF, enough to
  test our RAF metadata reader.
"""

from __future__ import annotations

import io
import struct
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image

# --------------------------------------------------------------------------------------------
# Minimal TIFF writer
# --------------------------------------------------------------------------------------------

BYTE, ASCII, SHORT, LONG, RATIONAL, UNDEFINED, SRATIONAL = 1, 2, 3, 4, 5, 7, 10
_TYPE_SIZE = {BYTE: 1, ASCII: 1, SHORT: 2, LONG: 4, RATIONAL: 8, UNDEFINED: 1, SRATIONAL: 8}


@dataclass
class _Entry:
    tag: int
    typ: int
    values: object  # bytes for ASCII/UNDEFINED/BYTE, tuple of ints / (num, den) pairs otherwise


def _encode_values(typ: int, values: object) -> tuple[bytes, int]:
    if typ == ASCII:
        assert isinstance(values, str)
        raw = values.encode("ascii") + b"\0"
        return raw, len(raw)
    if typ in (BYTE, UNDEFINED):
        assert isinstance(values, bytes | bytearray)
        return bytes(values), len(values)
    assert isinstance(values, tuple | list)
    if typ == SHORT:
        return struct.pack(f"<{len(values)}H", *values), len(values)
    if typ == LONG:
        return struct.pack(f"<{len(values)}I", *values), len(values)
    if typ in (RATIONAL, SRATIONAL):
        fmt = "<ii" if typ == SRATIONAL else "<II"
        return b"".join(struct.pack(fmt, n, d) for n, d in values), len(values)
    raise ValueError(typ)


class _TiffBuilder:
    """Builds a little-endian TIFF with chained/sub IFDs and data blobs.

    Offsets are resolved in two passes: IFDs are laid out first, then blobs.
    """

    def __init__(self) -> None:
        self.buf = bytearray(b"II*\0\0\0\0\0")

    def _align(self) -> None:
        if len(self.buf) % 2:
            self.buf += b"\0"

    def add_blob(self, data: bytes) -> int:
        self._align()
        off = len(self.buf)
        self.buf += data
        return off

    def add_ifd(self, entries: list[_Entry], next_ifd: int = 0) -> int:
        """Write an IFD; returns its offset. ``next_ifd`` can be patched later."""
        entries = sorted(entries, key=lambda e: e.tag)
        self._align()
        ifd_off = len(self.buf)
        size = 2 + 12 * len(entries) + 4
        self.buf += b"\0" * size
        body = bytearray(struct.pack("<H", len(entries)))
        for e in entries:
            raw, count = _encode_values(e.typ, e.values)
            val = raw.ljust(4, b"\0") if len(raw) <= 4 else struct.pack("<I", self.add_blob(raw))
            body += struct.pack("<HHI", e.tag, e.typ, count) + val
        body += struct.pack("<I", next_ifd)
        self.buf[ifd_off : ifd_off + size] = body
        return ifd_off

    def set_first_ifd(self, off: int) -> None:
        self.buf[4:8] = struct.pack("<I", off)

    def patch_long(self, ifd_off: int, tag: int, value: int) -> None:
        count = struct.unpack_from("<H", self.buf, ifd_off)[0]
        for i in range(count):
            p = ifd_off + 2 + 12 * i
            t = struct.unpack_from("<H", self.buf, p)[0]
            if t == tag:
                self.buf[p + 8 : p + 12] = struct.pack("<I", value)
                return
        raise KeyError(tag)


def _exif_datetime(dt: datetime) -> str:
    return dt.strftime("%Y:%m:%d %H:%M:%S")


@dataclass
class ExifInfo:
    capture_time: datetime | None = datetime(2026, 5, 17, 14, 30, 5)
    subsec: str | None = "42"
    make: str = "LAICA Test"
    model: str = "Synthetic One"
    serial: str | None = "SN123456"
    orientation: int = 1
    # Exposure data (feature 002 US4); None = tag not written. Rationals are (num, den).
    lens: str | None = None
    focal_length: tuple[int, int] | None = None
    f_number: tuple[int, int] | None = None
    exposure_time: tuple[int, int] | None = None
    iso: int | None = None
    exposure_bias: tuple[int, int] | None = None


EXPOSURE = ExifInfo(lens="LAICA 50mm F1.8", focal_length=(50, 1), f_number=(28, 10),
                    exposure_time=(1, 250), iso=400, exposure_bias=(2, 3))


def _exif_ifd_entries(info: ExifInfo) -> list[_Entry]:
    entries: list[_Entry] = []
    if info.capture_time is not None:
        entries.append(_Entry(36867, ASCII, _exif_datetime(info.capture_time)))  # DateTimeOriginal
        entries.append(_Entry(36868, ASCII, _exif_datetime(info.capture_time)))  # DateTimeDigitized
    if info.subsec is not None:
        entries.append(_Entry(37521, ASCII, info.subsec))  # SubSecTimeOriginal
    if info.serial is not None:
        entries.append(_Entry(42033, ASCII, info.serial))  # BodySerialNumber
    entries.append(_Entry(36864, UNDEFINED, b"0231"))  # ExifVersion
    if info.lens is not None:
        entries.append(_Entry(0xA434, ASCII, info.lens))  # LensModel
    if info.focal_length is not None:
        entries.append(_Entry(0x920A, RATIONAL, (info.focal_length,)))
    if info.f_number is not None:
        entries.append(_Entry(0x829D, RATIONAL, (info.f_number,)))
    if info.exposure_time is not None:
        entries.append(_Entry(0x829A, RATIONAL, (info.exposure_time,)))
    if info.iso is not None:
        entries.append(_Entry(0x8827, SHORT, (info.iso,)))
    if info.exposure_bias is not None:
        entries.append(_Entry(0x9204, SRATIONAL, (info.exposure_bias,)))
    return entries


def jpeg_bytes(width: int, height: int, color: tuple[int, int, int] = (90, 140, 200),
               exif: ExifInfo | None = None, quality: int = 85, image: Image.Image | None = None) -> bytes:
    """A JPEG with a simple gradient (so scaling is visible) and optional EXIF.

    ``image`` replaces the gradient (synthetic scenes for grouping tests, tests/helpers/scenes.py).
    """
    if image is not None:
        rgb = image.convert("RGB")
    else:
        img = Image.linear_gradient("L").resize((width, height))
        rgb = Image.merge("RGB", [img.point(lambda v, c=c: (v * c) // 255) for c in color])
    out = io.BytesIO()
    kwargs: dict[str, object] = {"quality": quality}
    if exif is not None:
        ex = Image.Exif()
        ex[0x010F] = exif.make
        ex[0x0110] = exif.model
        ex[0x0112] = exif.orientation
        sub = ex.get_ifd(0x8769)
        if exif.capture_time is not None:
            sub[36867] = _exif_datetime(exif.capture_time)
            sub[36868] = _exif_datetime(exif.capture_time)
        if exif.subsec is not None:
            sub[37521] = exif.subsec
        if exif.serial is not None:
            sub[42033] = exif.serial
        from PIL.TiffImagePlugin import IFDRational

        if exif.lens is not None:
            sub[0xA434] = exif.lens
        for tag, value in ((0x920A, exif.focal_length), (0x829D, exif.f_number),
                           (0x829A, exif.exposure_time), (0x9204, exif.exposure_bias)):
            if value is not None:
                sub[tag] = IFDRational(*value)
        if exif.iso is not None:
            sub[0x8827] = exif.iso
        kwargs["exif"] = ex.tobytes()
    rgb.save(out, "JPEG", **kwargs)
    return out.getvalue()


def write_jpeg(path: Path, width: int = 640, height: int = 427, exif: ExifInfo | None = None,
               color: tuple[int, int, int] = (90, 140, 200), image: Image.Image | None = None) -> Path:
    path.write_bytes(jpeg_bytes(width, height, color=color, exif=exif, image=image))
    return path


# --------------------------------------------------------------------------------------------
# DNG
# --------------------------------------------------------------------------------------------


def make_dng(path: Path, width: int = 600, height: int = 400,
             preview_size: tuple[int, int] | None = None,
             exif: ExifInfo | None = None) -> Path:
    """Write a valid DNG with a CFA raw image and an embedded JPEG preview.

    ``preview_size`` defaults to the full size; pass something smaller to create a
    "small-preview" RAW.
    """
    exif = exif or ExifInfo()
    pw, ph = preview_size or (width, height)
    preview = jpeg_bytes(pw, ph, color=(200, 150, 90))

    # Bayer RGGB mosaic of a smooth gradient, 16-bit little endian, 12-bit values.
    import numpy as np

    xs = 400 + (np.arange(width, dtype=np.int64) * 3000) // max(width - 1, 1)
    ys = (np.arange(height, dtype=np.int64) * 200) // max(height - 1, 1)
    base = np.broadcast_to(xs, (height, width)).copy()
    mosaic = (base * 3) // 4  # green
    mosaic[0::2, 0::2] = base[0::2, 0::2]  # red
    mosaic[1::2, 1::2] = base[1::2, 1::2] // 2  # blue
    mosaic += ys[:, None]
    raw = mosaic.astype("<u2").tobytes()

    t = _TiffBuilder()
    raw_off = t.add_blob(bytes(raw))
    prev_off = t.add_blob(preview)

    raw_ifd = t.add_ifd([
        _Entry(254, LONG, (0,)),  # NewSubFileType: main image
        _Entry(256, LONG, (width,)),
        _Entry(257, LONG, (height,)),
        _Entry(258, SHORT, (16,)),
        _Entry(259, SHORT, (1,)),  # uncompressed
        _Entry(262, SHORT, (32803,)),  # CFA
        _Entry(273, LONG, (raw_off,)),
        _Entry(277, SHORT, (1,)),
        _Entry(278, LONG, (height,)),
        _Entry(279, LONG, (len(raw),)),
        _Entry(284, SHORT, (1,)),
        _Entry(33421, SHORT, (2, 2)),  # CFARepeatPatternDim
        _Entry(33422, BYTE, bytes([0, 1, 1, 2])),  # CFAPattern RGGB
        _Entry(50714, SHORT, (0,)),  # BlackLevel
        _Entry(50717, SHORT, (4095,)),  # WhiteLevel
    ])
    exif_ifd = t.add_ifd(_exif_ifd_entries(exif))

    ifd0_entries = [
        _Entry(254, LONG, (1,)),  # reduced-resolution preview
        _Entry(256, LONG, (pw,)),
        _Entry(257, LONG, (ph,)),
        _Entry(258, SHORT, (8, 8, 8)),
        _Entry(259, SHORT, (7,)),  # JPEG
        _Entry(262, SHORT, (6,)),  # YCbCr
        _Entry(271, ASCII, exif.make),
        _Entry(272, ASCII, exif.model),
        _Entry(273, LONG, (prev_off,)),
        _Entry(274, SHORT, (exif.orientation,)),
        _Entry(277, SHORT, (3,)),
        _Entry(278, LONG, (ph,)),
        _Entry(279, LONG, (len(preview),)),
        _Entry(284, SHORT, (1,)),
        _Entry(330, LONG, (raw_ifd,)),  # SubIFDs
        _Entry(34665, LONG, (exif_ifd,)),  # ExifIFD
        _Entry(50706, BYTE, bytes([1, 4, 0, 0])),  # DNGVersion
        _Entry(50707, BYTE, bytes([1, 1, 0, 0])),  # DNGBackwardVersion
        _Entry(50708, ASCII, f"{exif.make} {exif.model}"),  # UniqueCameraModel
        _Entry(50721, SRATIONAL, [(10000, 10000), (0, 10000), (0, 10000),
                                  (0, 10000), (10000, 10000), (0, 10000),
                                  (0, 10000), (0, 10000), (10000, 10000)]),  # ColorMatrix1
        _Entry(50728, RATIONAL, [(1, 2), (1, 1), (1, 2)]),  # AsShotNeutral
        _Entry(50778, SHORT, (21,)),  # CalibrationIlluminant1 = D65
    ]
    if exif.capture_time is not None:
        ifd0_entries.append(_Entry(306, ASCII, _exif_datetime(exif.capture_time)))
    ifd0 = t.add_ifd(ifd0_entries)
    t.set_first_ifd(ifd0)
    path.write_bytes(bytes(t.buf))
    return path


# --------------------------------------------------------------------------------------------
# CR3-like ISO-BMFF
# --------------------------------------------------------------------------------------------

CANON_CR3_UUID = bytes.fromhex("85c0b687820f11e08111f4ce462b6a48")
CANON_PRVW_UUID = bytes.fromhex("eaf42b5e1c984b88b9fbb7dc406e4d16")


def _box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", 8 + len(payload)) + kind + payload


def _tiff_block(entries: list[_Entry]) -> bytes:
    t = _TiffBuilder()
    off = t.add_ifd(entries)
    t.set_first_ifd(off)
    return bytes(t.buf)


def make_cr3(path: Path, exif: ExifInfo | None = None,
             preview_size: tuple[int, int] = (320, 213)) -> Path:
    """Write a CR3-shaped file with CMT1 (IFD0), CMT2 (EXIF) and CMT3 (maker notes)."""
    exif = exif or ExifInfo()
    cmt1 = _tiff_block([
        _Entry(271, ASCII, exif.make),
        _Entry(272, ASCII, exif.model),
        _Entry(274, SHORT, (exif.orientation,)),
    ])
    cmt2 = _tiff_block(_exif_ifd_entries(exif))
    # Canon maker notes: tag 0x0008 FileNumber (LONG) and 0x000c SerialNumber (LONG).
    cmt3 = _tiff_block([_Entry(0x0008, LONG, (1230045,))])
    prvw = jpeg_bytes(*preview_size)
    canon_uuid = _box(b"uuid", CANON_CR3_UUID + _box(b"CMT1", cmt1) + _box(b"CMT2", cmt2)
                      + _box(b"CMT3", cmt3))
    moov = _box(b"moov", canon_uuid)
    prvw_box = _box(b"uuid", CANON_PRVW_UUID + b"\0" * 8
                    + _box(b"PRVW", b"\0" * 6 + struct.pack(">HHI", *preview_size, len(prvw))
                           + prvw))
    ftyp = _box(b"ftyp", b"crx " + b"\0\0\0\1" + b"crx isom")
    path.write_bytes(ftyp + moov + prvw_box)
    return path


# --------------------------------------------------------------------------------------------
# RAF-like header
# --------------------------------------------------------------------------------------------


def make_raf(path: Path, exif: ExifInfo | None = None,
             preview_size: tuple[int, int] = (320, 213)) -> Path:
    """Write a RAF header whose embedded JPEG (offset at byte 84) carries the EXIF."""
    exif = exif or ExifInfo()
    jpg = jpeg_bytes(*preview_size, exif=exif)
    header = bytearray(b"FUJIFILMCCD-RAW 0201FF383501")
    header = header.ljust(84, b"\0")
    jpeg_offset = 160
    header += struct.pack(">II", jpeg_offset, len(jpg))
    header = header.ljust(jpeg_offset, b"\0")
    path.write_bytes(bytes(header) + jpg)
    return path
