"""Exact duplicates (feature 015, contracts/duplicates.md) with real files."""

from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

from laica.core import duplicates
from laica.core.metadata import read_metadata
from laica.core.models import Item
from laica.core.scanner import scan_folder
from laica.core.similarity import Descriptor
from laica.imaging.decode_pool import content_hash_task, descriptor_batch_task
from tests.helpers.raw_fixtures import ExifInfo, make_dng, write_jpeg
from tests.helpers.scenes import scene


def _strip_exif(src: Path, dst: Path) -> None:
    """Copy a JPEG without its APP1 (EXIF) segment and without re-encoding the image."""
    data = src.read_bytes()
    out, i = bytearray(data[:2]), 2
    while i < len(data) and data[i] == 0xFF and data[i + 1] != 0xDA:
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if data[i + 1] != 0xE1:
            out += data[i:i + 2 + length]
        i += 2 + length
    out += data[i:]
    dst.write_bytes(bytes(out))


def _analyse(folder: Path) -> tuple[dict[str, Item], dict[str, Descriptor | None]]:
    items = {it.base_key: it for it in scan_folder(folder)}
    for it in items.values():
        meta = read_metadata(it, folder)
        it.full_width, it.full_height, it.orientation = meta.full_width, meta.full_height, meta.orientation
        it.capture_time, it.capture_time_is_fallback, it.shot = meta.capture_time, meta.is_fallback, meta.shot
    descs = {k: (Descriptor.from_bytes(d) if d else None)
             for k, _sig, d in descriptor_batch_task(list(items.values()), folder, None)}
    return items, descs


def _find(folder: Path) -> dict[str, str]:
    items, descs = _analyse(folder)
    cands = duplicates.candidates(list(items.values()), descs)
    todo = [items[k] for s in cands for k in s]
    hashes = {(k, kind): h for k, _sig, kind, h in content_hash_task(todo, folder) if h}
    return duplicates.copies(duplicates.duplicate_sets(cands, hashes), items)


def test_copies_with_other_names_dates_and_exif_are_found(tmp_path: Path) -> None:
    folder = tmp_path / "shoot"
    folder.mkdir()
    img = scene("bird", 3).resize((600, 400))
    exif = ExifInfo(capture_time=datetime(2026, 5, 17, 14, 30, 5), orientation=6)
    write_jpeg(folder / "DSCF0001.JPG", exif=exif, image=img)
    shutil.copy(folder / "DSCF0001.JPG", folder / "renamed_copy.jpg")  # another name
    _strip_exif(folder / "DSCF0001.JPG", folder / "no_exif.jpg")  # EXIF (and orientation) gone
    shutil.copy(folder / "DSCF0001.JPG", folder / "redated.jpg")
    os.utime(folder / "redated.jpg", (1_900_000_000, 1_900_000_000))  # other (later) file dates
    # Very similar, but not the same picture: one pixel differs.
    other = img.copy()
    other.putpixel((10, 10), (255, 0, 0))
    write_jpeg(folder / "DSCF0002.JPG", exif=exif, image=other)
    # Another scene altogether.
    write_jpeg(folder / "DSCF0003.JPG", exif=exif, image=scene("person", 4).resize((600, 400)))
    copy_of = _find(folder)
    assert set(copy_of) == {"renamed_copy", "no_exif", "redated"}
    assert set(copy_of.values()) == {"dscf0001"}  # the original: a real capture time, full EXIF
    assert "dscf0002" not in copy_of and "dscf0003" not in copy_of


def test_a_pair_beats_a_jpeg_only_copy_and_raw_copies_match(tmp_path: Path) -> None:
    folder = tmp_path / "shoot"
    folder.mkdir()
    img = scene("bird", 5).resize((600, 400))
    write_jpeg(folder / "IMG_1.JPG", image=img)
    make_dng(folder / "IMG_1.DNG", 600, 400)
    shutil.copy(folder / "IMG_1.JPG", folder / "export_1.jpg")  # the JPEG alone
    make_dng(folder / "IMG_2.DNG", 600, 400)  # a RAW-only photo …
    shutil.copy(folder / "IMG_2.DNG", folder / "backup_2.dng")  # … and its backup copy
    copy_of = _find(folder)
    assert copy_of.get("export_1") == "img_1"
    assert copy_of.get("backup_2") == "img_2"
    assert "img_2" not in copy_of and "img_1" not in copy_of


def test_one_exposure_saved_twice_by_the_camera_is_not_a_duplicate() -> None:
    """Film simulation / white balance brackets: the same RAW data, different JPEGs."""
    hashes = {("a", "raw"): "R", ("b", "raw"): "R", ("a", "jpeg"): "J1", ("b", "jpeg"): "J2"}
    assert duplicates.duplicate_sets([["a", "b"]], hashes) == []
    hashes[("b", "jpeg")] = "J1"
    assert duplicates.duplicate_sets([["a", "b"]], hashes) == [["a", "b"]]
    only_jpeg = {("a", "raw"): "R", ("a", "jpeg"): "J1", ("c", "jpeg"): "J1"}  # a pair and a JPEG copy
    assert duplicates.duplicate_sets([["a", "c"]], only_jpeg) == [["a", "c"]]


def test_candidates_read_no_file(tmp_path: Path) -> None:
    """Byte copies are candidates by file size alone; other photos need equal dimensions and grids."""
    folder = tmp_path / "shoot"
    folder.mkdir()
    write_jpeg(folder / "A.JPG", image=scene("bird", 1).resize((600, 400)))
    shutil.copy(folder / "A.JPG", folder / "B.JPG")
    write_jpeg(folder / "C.JPG", image=scene("person", 2).resize((600, 400)))
    items, descs = _analyse(folder)
    for it in items.values():  # nothing to read: sizes and descriptors only
        for f in it.files:
            (folder / f.name).unlink()
    assert duplicates.candidates(list(items.values()), descs) == [["a", "b"]]
    for it in items.values():
        it.full_width = None  # unknown dimensions: the size still finds the byte copy
    assert duplicates.candidates(list(items.values()), descs) == [["a", "b"]]
