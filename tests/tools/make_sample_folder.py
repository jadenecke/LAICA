"""Create a folder for manual validation (quickstart.md).

    python -m tests.tools.make_sample_folder /tmp/laica-sample --pairs 20 --raw-only 3 \
        --jpeg-only 3 --sidecars 5

Creates JPEG+RAW pairs (a synthetic DNG stands in for the RAW), RAW-only and JPEG-only files,
shared and file-specific ``.xmp`` sidecars, one corrupt file, one ``.txt`` file and one RAW with
a small embedded preview (``small-preview``). The JPEGs carry distinct EXIF capture times,
sub-seconds and a serial number, so fingerprints can be checked.
"""

from __future__ import annotations

import argparse
import colorsys
from datetime import datetime, timedelta
from pathlib import Path

from tests.helpers.raw_fixtures import ExifInfo, make_dng, write_jpeg

START = datetime(2026, 6, 1, 9, 0, 0)


def _color(i: int) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb((i * 0.137) % 1.0, 0.55, 0.95)
    return int(r * 255), int(g * 255), int(b * 255)


def make_sample_folder(
    folder: Path,
    pairs: int = 20,
    raw_only: int = 3,
    jpeg_only: int = 3,
    sidecars: int = 5,
    size: tuple[int, int] = (1200, 800),
    serial: str = "SN-LAICA-001",
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    n = 0

    def exif(i: int) -> ExifInfo:
        t = START + timedelta(seconds=i * 2)
        return ExifInfo(capture_time=t, subsec=f"{(i * 7) % 100:02d}", serial=serial, orientation=1)

    for i in range(pairs):
        base = f"IMG_{1000 + n:04d}"
        write_jpeg(folder / f"{base}.JPG", *size, exif=exif(n), color=_color(n))
        make_dng(folder / f"{base}.DNG", width=600, height=400, exif=exif(n))
        if i < sidecars:
            if i % 2 == 0:
                (folder / f"{base}.xmp").write_text("<x:xmpmeta/>")
            else:
                (folder / f"{base}.DNG.xmp").write_text("<x:xmpmeta/>")
        n += 1
    for _ in range(raw_only):
        base = f"IMG_{1000 + n:04d}"
        make_dng(folder / f"{base}.DNG", width=600, height=400, exif=exif(n))
        n += 1
    for _ in range(jpeg_only):
        base = f"IMG_{1000 + n:04d}"
        write_jpeg(folder / f"{base}.JPG", *size, exif=exif(n), color=_color(n))
        n += 1
    make_dng(folder / "small-preview.DNG", width=2400, height=1600, preview_size=(320, 213), exif=exif(n))
    (folder / "CORRUPT.JPG").write_bytes(b"\xff\xd8not really a jpeg")
    (folder / "notes.txt").write_text("not an image")
    return folder


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--pairs", type=int, default=20)
    ap.add_argument("--raw-only", type=int, default=3)
    ap.add_argument("--jpeg-only", type=int, default=3)
    ap.add_argument("--sidecars", type=int, default=5)
    a = ap.parse_args()
    make_sample_folder(a.folder, a.pairs, a.raw_only, a.jpeg_only, a.sidecars)
    print(f"Sample folder written to {a.folder}")


if __name__ == "__main__":
    main()
