"""Generated EXIF / maker-note files for the image-type tests (feature 004, research T12).

Real files of other makers are not part of acceptance (clarification); these files carry each
maker's documented markings instead. The EXIF block is written byte by byte so the maker note's
absolute offset — which several makers' value offsets are relative to — is known exactly.

    make_jpeg(path, make="FUJIFILM", maker="fujifilm",
              maker_tags={0x1150: (LONG, (128,)), 0x1151: (SHORT, (3,))})

``maker_tags`` / ``exif`` map a tag to ``(type, values)``; ``values`` is a tuple of ints, of
``(num, den)`` pairs for (S)RATIONAL, ``str`` for ASCII, ``bytes`` for UNDEFINED / BYTE. A value of
the form ``(IFD, {tag: (type, values)})`` writes a sub-IFD (OM System camera settings).
"""

from __future__ import annotations

import io
import struct
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

BYTE, ASCII, SHORT, LONG, RATIONAL, UNDEFINED, SSHORT, SLONG, SRATIONAL, IFD = 1, 2, 3, 4, 5, 7, 8, 9, 10, 13
_SIZE = {BYTE: 1, ASCII: 1, SHORT: 2, LONG: 4, RATIONAL: 8, UNDEFINED: 1, SSHORT: 2, SLONG: 4,
         SRATIONAL: 8, IFD: 4}
_FMT = {SHORT: "H", LONG: "I", SSHORT: "h", SLONG: "i", IFD: "I"}

Tags = Mapping[int, tuple[int, Any]]


def _encode(bo: str, typ: int, values: Any) -> tuple[bytes, int]:
    if typ == ASCII:
        raw = str(values).encode("latin-1") + b"\0"
        return raw, len(raw)
    if typ in (BYTE, UNDEFINED):
        return bytes(values), len(values)
    if typ in (RATIONAL, SRATIONAL):
        fmt = "ii" if typ == SRATIONAL else "II"
        return b"".join(struct.pack(bo + fmt, n, d) for n, d in values), len(values)
    return struct.pack(bo + f"{len(values)}{_FMT[typ]}", *values), len(values)


def ifd_bytes(tags: Tags, at: int, origin: int, bo: str = "<", next_ifd: int = 0) -> bytes:
    """One IFD written at absolute position ``at``; offsets in it are relative to ``origin``.

    Values longer than 4 bytes and sub-IFDs follow the IFD directly.
    """
    entries = sorted(tags.items())
    head_size = 2 + 12 * len(entries) + 4
    data = bytearray()
    body = bytearray(struct.pack(bo + "H", len(entries)))

    def place(raw: bytes) -> int:
        if len(data) % 2:
            data.append(0)
        pos = at + head_size + len(data)
        data.extend(raw)
        return pos - origin

    for tag, (typ, values) in entries:
        if typ == IFD:
            if len(data) % 2:
                data.append(0)
            pos = at + head_size + len(data)
            data.extend(ifd_bytes(values, pos, origin, bo))
            body += struct.pack(bo + "HHI", tag, LONG, 1) + struct.pack(bo + "I", pos - origin)
            continue
        raw, count = _encode(bo, typ, values)
        val = raw.ljust(4, b"\x00") if len(raw) <= 4 else struct.pack(bo + "I", place(raw))
        body += struct.pack(bo + "HHI", tag, typ, count) + val
    body += struct.pack(bo + "I", next_ifd)
    return bytes(body) + bytes(data)


# --------------------------------------------------------------------------------------------
# Maker-note layouts (offsets: see laica.core.makernotes)
# --------------------------------------------------------------------------------------------


def maker_note(maker: str, tags: Tags, base: int, bo: str = "<") -> bytes:
    """The maker-note blob for ``maker``, placed at absolute TIFF offset ``base``."""
    if maker == "fujifilm":  # "FUJIFILM" + IFD offset; offsets relative to the note; always LE
        return b"FUJIFILM" + struct.pack("<I", 12) + ifd_bytes(tags, base + 12, base, "<")
    if maker == "canon":  # plain IFD; offsets relative to the TIFF header
        return ifd_bytes(tags, base, 0, bo)
    if maker == "nikon":  # "Nikon\0" + version + its own TIFF header; offsets relative to that
        tiff = b"II*\0" + struct.pack("<I", 8)
        return b"Nikon\0\x02\x10\0\0" + tiff + ifd_bytes(tags, 8, 0, "<")
    if maker == "sony":  # "SONY DSC \0\0\0" + IFD; offsets relative to the TIFF header
        return b"SONY DSC \0\0\0" + ifd_bytes(tags, base + 12, 0, bo)
    if maker == "olympus":  # "OLYMPUS\0II" + version + IFD; offsets relative to the note
        return b"OLYMPUS\0II\x03\0" + ifd_bytes(tags, base + 12, base, "<")
    if maker == "omsystem":  # "OM SYSTEM\0\0\0II" + version + IFD; offsets relative to the note
        return b"OM SYSTEM\0\0\0II\x04\0" + ifd_bytes(tags, base + 16, base, "<")
    if maker == "panasonic":  # "Panasonic\0\0\0" + IFD; offsets relative to the TIFF header
        return b"Panasonic\0\0\0" + ifd_bytes(tags, base + 12, 0, bo)
    raise ValueError(maker)


def exif_tiff(*, make: str, model: str, serial: str | None, capture_time: datetime | None,
              exif: Tags | None = None, maker: str | None = None, maker_tags: Tags | None = None,
              bo: str = "<", orientation: int = 1) -> bytes:
    """A complete TIFF-structured EXIF block (the payload of a JPEG APP1 'Exif' segment)."""
    ifd0_tags: dict[int, tuple[int, Any]] = {
        0x010F: (ASCII, make), 0x0110: (ASCII, model), 0x0112: (SHORT, (orientation,)),
        0x8769: (LONG, (0,)),
    }
    sub: dict[int, tuple[int, Any]] = {0x9000: (UNDEFINED, b"0231")}
    if capture_time is not None:
        stamp = capture_time.strftime("%Y:%m:%d %H:%M:%S")
        sub[0x9003] = (ASCII, stamp)
        sub[0x9004] = (ASCII, stamp)
        sub[0x9291] = (ASCII, f"{capture_time.microsecond // 10000:02d}")
    if serial is not None:
        sub[0xA431] = (ASCII, serial)
    sub.update(exif or {})
    header = (b"II*\0" if bo == "<" else b"MM\0*") + struct.pack(bo + "I", 8)
    ifd0 = ifd_bytes(ifd0_tags, 8, 0, bo)
    exif_at = 8 + len(ifd0)
    exif_at += exif_at % 2
    ifd0_tags[0x8769] = (LONG, (exif_at,))
    ifd0 = ifd_bytes(ifd0_tags, 8, 0, bo)
    if maker is None:
        sub_ifd = ifd_bytes(sub, exif_at, 0, bo)
        return header + ifd0.ljust(exif_at - 8, b"\0") + sub_ifd
    # The maker note goes last: the EXIF IFD's length does not depend on where it points, so
    # lay out the IFD once to find the note's position, then write both.
    head = _ifd_with_external(sub, exif_at, bo, 0x927C, 0, 0)
    mn_at = exif_at + len(head)
    mn_at += mn_at % 2
    note = maker_note(maker, maker_tags or {}, mn_at, bo)
    head = _ifd_with_external(sub, exif_at, bo, 0x927C, len(note), mn_at)
    body = header + ifd0.ljust(exif_at - 8, b"\0") + head
    return body.ljust(mn_at, b"\0") + note


def _ifd_with_external(tags: Tags, at: int, bo: str, ext_tag: int, ext_len: int, ext_at: int) -> bytes:
    """``ifd_bytes`` plus one UNDEFINED entry whose data lies elsewhere (the maker note)."""
    entries = sorted(tags.items())
    n = len(entries) + 1
    head_size = 2 + 12 * n + 4
    data = bytearray()
    body = bytearray(struct.pack(bo + "H", n))
    rows: list[tuple[int, bytes]] = []
    for tag, (typ, values) in entries:
        raw, count = _encode(bo, typ, values)
        if len(raw) <= 4:
            val = raw.ljust(4, b"\0")
        else:
            if len(data) % 2:
                data.append(0)
            val = struct.pack(bo + "I", at + head_size + len(data))
            data.extend(raw)
        rows.append((tag, struct.pack(bo + "HHI", tag, typ, count) + val))
    rows.append((ext_tag, struct.pack(bo + "HHI", ext_tag, UNDEFINED, ext_len) + struct.pack(bo + "I", ext_at)))
    for _tag, row in sorted(rows):
        body += row
    body += struct.pack(bo + "I", 0)
    return bytes(body) + bytes(data)


# --------------------------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------------------------


def _plain_jpeg(image: Image.Image | None, size: tuple[int, int]) -> bytes:
    img = image.convert("RGB") if image is not None else Image.linear_gradient("L").resize(size).convert("RGB")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=80)
    return out.getvalue()


def jpeg_with_exif(tiff: bytes, image: Image.Image | None = None, size: tuple[int, int] = (160, 107)) -> bytes:
    """A JPEG whose first segment after SOI is APP1 'Exif' with ``tiff``."""
    jpg = _plain_jpeg(image, size)
    payload = b"Exif\0\0" + tiff
    if len(payload) + 2 > 0xFFFF:
        raise ValueError("EXIF block too large for one APP1 segment")
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    return jpg[:2] + app1 + jpg[2:]


def make_jpeg(path: Path, *, make: str = "FUJIFILM", model: str = "X-T5", serial: str | None = "SN1",
              capture_time: datetime | None = datetime(2026, 11, 30, 22, 58, 13),
              exif: Tags | None = None, maker: str | None = None, maker_tags: Tags | None = None,
              image: Image.Image | None = None, bo: str = "<", orientation: int = 1) -> Path:
    tiff = exif_tiff(make=make, model=model, serial=serial, capture_time=capture_time, exif=exif,
                     maker=maker, maker_tags=maker_tags, bo=bo, orientation=orientation)
    path.write_bytes(jpeg_with_exif(tiff, image))
    return path


def make_raf(path: Path, jpeg: bytes) -> Path:
    """A RAF header whose embedded JPEG (offset at bytes 84–92) is ``jpeg``."""
    header = bytearray(b"FUJIFILMCCD-RAW 0201FF383501").ljust(84, b"\0")
    offset = 160
    header += struct.pack(">II", offset, len(jpeg))
    path.write_bytes(bytes(header.ljust(offset, b"\0")) + jpeg)
    return path


# --------------------------------------------------------------------------------------------
# Convenience: common EXIF exposure tags
# --------------------------------------------------------------------------------------------


def exposure(*, time: tuple[int, int] = (1, 125), f: tuple[int, int] = (18, 10), iso: int = 2500,
             bias: tuple[int, int] = (1, 3), focal: tuple[int, int] = (30, 1)) -> dict[int, tuple[int, Any]]:
    return {0x829A: (RATIONAL, (time,)), 0x829D: (RATIONAL, (f,)), 0x8827: (SHORT, (iso,)),
            0x9204: (SRATIONAL, (bias,)), 0x920A: (RATIONAL, (focal,))}


def fuji(**tags: int | tuple[int, ...]) -> dict[int, tuple[int, Any]]:
    """Fujifilm maker tags by name, e.g. ``fuji(composite=128, composite_count=3)``."""
    ids = {
        "picture_mode": (0x1031, SHORT), "exposure_count": (0x1032, SHORT),
        "multiple_exposure": (0x1037, SHORT), "auto_bracketing": (0x1100, SHORT),
        "sequence": (0x1101, SHORT), "wb_bracketing": (0x1102, SSHORT), "drive": (0x1103, LONG),
        "pixel_shift_shots": (0x1105, SHORT), "composite": (0x1150, LONG),
        "composite_count": (0x1151, SHORT), "composite_count2": (0x1152, SHORT),
        "panorama_angle": (0x1153, SHORT), "panorama_direction": (0x1154, SHORT),
        "film_mode": (0x1401, SHORT), "dr_setting": (0x1402, SHORT), "dr": (0x1403, SHORT),
        "auto_dr": (0x140B, SHORT),
    }
    out: dict[int, tuple[int, Any]] = {}
    for name, value in tags.items():
        tag, typ = ids[name]
        out[tag] = (typ, value if isinstance(value, tuple) else (value,))
    return out


# --------------------------------------------------------------------------------------------
# Folders of generated Fujifilm shots (UI and stack tests)
# --------------------------------------------------------------------------------------------


def fuji_series(folder: Path, shots: Iterable[tuple[str, datetime, Tags, Tags | None]],
                image: Image.Image | None = None, raw: bool = False) -> Path:
    """Write ``(name stem, capture time, Fujifilm maker tags, EXIF overrides)`` shots as JPEGs
    (plus a RAF with the same embedded JPEG when ``raw``)."""
    folder.mkdir(parents=True, exist_ok=True)
    for stem, when, tags, exif_over in shots:
        exif = {**exposure(), **(exif_over or {})}
        path = make_jpeg(folder / f"{stem}.JPG", capture_time=when, exif=exif, maker="fujifilm",
                         maker_tags=tags, image=image)
        if raw:
            make_raf(folder / f"{stem}.RAF", path.read_bytes())
    return folder
