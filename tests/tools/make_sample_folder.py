"""Create a folder for manual validation (quickstart.md).

    python -m tests.tools.make_sample_folder /tmp/laica-sample --pairs 20 --raw-only 3 \
        --jpeg-only 3 --sidecars 5

    python -m tests.tools.make_sample_folder /tmp/laica-groups --groups

Creates JPEG+RAW pairs (a synthetic DNG stands in for the RAW), RAW-only and JPEG-only files,
shared and file-specific ``.xmp`` sidecars, one corrupt file, one ``.txt`` file and one RAW with
a small embedded preview (``small-preview``). The JPEGs carry distinct EXIF capture times,
sub-seconds and a serial number, so fingerprints can be checked.

``--groups`` (feature 003, quickstart.md) instead writes series for grouping: three bursts (12,
6 and 4 frames), a scene change within one second, the same scene again after 3 minutes, a slow
pan, eight singles and a second day, plus ``groups.json`` with the expected groups.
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


def make_groups_folder(folder: Path, size: tuple[int, int] = (1200, 800)) -> Path:
    """The grouping sample of quickstart.md; ``groups.json`` lists the expected groups."""
    import json

    from tests.helpers import scenes

    day1 = datetime(2026, 6, 14, 9, 41, 0)
    series: list[tuple[str, list[scenes.Shot]]] = [
        ("burst of 12 (JPG+RAW)", scenes.shots("heron", scenes.burst(12, seed=11, kind="bird", size=size),
                                               day1, 0.2, raw=True)),
        ("scene change within a second: burst of 6",
         scenes.shots("runner", scenes.burst(6, seed=12, kind="person", size=size), day1 + timedelta(seconds=2.7), 0.3)),
        ("burst of 4", scenes.shots("trees", scenes.burst(4, seed=13, kind="forest", size=size),
                                    day1 + timedelta(minutes=1), 0.4)),
        ("same scene again after 3 minutes", scenes.shots("trees", scenes.burst(3, seed=13, kind="forest", size=size),
                                                          day1 + timedelta(minutes=4, seconds=2), 0.4, first=4)),
        ("slow pan (splits where the view has drifted)",
         scenes.shots("pan", scenes.pan(32, step=10 * size[0] // 240, size=size), day1 + timedelta(minutes=10), 5)),
    ]
    singles = [scenes.Shot(f"single_{i:04d}", scenes.scene(scenes.KINDS[i % 6], 100 + i, size=size),
                           day1 + timedelta(minutes=20 + i)) for i in range(8)]
    day2 = scenes.shots("duck", scenes.burst(5, seed=14, kind="water", size=size), datetime(2026, 6, 15, 7, 5), 0.5)
    shots = [s for _label, group in series for s in group] + singles + day2
    scenes.write_series(folder, shots)

    # Expected groups. The pan is grouped by the rules themselves (anchor check), measured on
    # the written files, so the file documents what "split where it drifted" means here.
    expected: list[list[str]] = [[s.name.lower() for s in g] for label, g in series if not label.startswith("slow")]
    pan_groups = _pan_groups(folder, [s.name.lower() for s in series[4][1]])
    expected += pan_groups + [[s.name.lower()] for s in singles] + [[s.name.lower() for s in day2]]
    (folder / "groups.json").write_text(json.dumps({"groups": expected}, indent=1))
    return folder


def _pan_groups(folder: Path, keys: list[str]) -> list[list[str]]:
    import tempfile

    from laica.core.grouping import suggest
    from laica.core.metadata import read_metadata
    from laica.core.scanner import scan_folder
    from laica.core.similarity import Descriptor
    from laica.imaging.decode_pool import descriptor_batch_task

    items = [it for it in scan_folder(folder) if it.base_key in keys]
    for it in items:
        it.capture_time = read_metadata(it, folder).capture_time
    with tempfile.TemporaryDirectory() as cache:
        rows = descriptor_batch_task(items, folder, cache)
    descs = {k: Descriptor.from_bytes(b) if b else None for k, _sig, b in rows}
    return [list(g.members) for g in suggest(items, descs).groups]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--pairs", type=int, default=20)
    ap.add_argument("--raw-only", type=int, default=3)
    ap.add_argument("--jpeg-only", type=int, default=3)
    ap.add_argument("--sidecars", type=int, default=5)
    ap.add_argument("--groups", action="store_true", help="series for grouping (feature 003) + groups.json")
    a = ap.parse_args()
    if a.groups:
        make_groups_folder(a.folder)
    else:
        make_sample_folder(a.folder, a.pairs, a.raw_only, a.jpeg_only, a.sidecars)
    print(f"Sample folder written to {a.folder}")


if __name__ == "__main__":
    main()
