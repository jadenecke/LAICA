"""Decode process pool (research R6): thumbnails and metadata off the GUI process."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from laica.core.models import PreviewState
from laica.core.scanner import scan_folder
from laica.imaging.decode_pool import DecodePool, metadata_task, thumbnail_task
from laica.imaging.thumbnail_cache import THUMB_EDGE, cache_key
from tests.helpers.raw_fixtures import ExifInfo, write_jpeg


@pytest.fixture(scope="module")
def pool() -> Iterator[DecodePool]:
    p = DecodePool(processes=2)
    yield p
    p.shutdown()


def test_runs_in_another_process(pool: DecodePool) -> None:
    assert pool.run(os.getpid) != os.getpid()
    assert pool.active


def test_thumbnail_task_decodes_then_hits_cache(pool: DecodePool, photo_dir: Path, tmp_path: Path) -> None:
    write_jpeg(photo_dir / "A.JPG", 2000, 1200, exif=ExifInfo(orientation=1))
    (it,) = scan_folder(photo_dir)
    src = it.preview_source
    key = cache_key(photo_dir / src.name, src.size_bytes, src.mtime_ns)
    cache_dir = str(tmp_path / "cache")
    first = pool.run(thumbnail_task, it, photo_dir, cache_dir, key, 160)
    assert first.state is PreviewState.READY and first.failure is None
    assert first.thumb is not None and max(first.thumb.width, first.thumb.height) == THUMB_EDGE
    assert len(first.thumb.data) == first.thumb.width * first.thumb.height * 4
    assert first.display is not None and max(first.display.width, first.display.height) == 160
    assert any((tmp_path / "cache").rglob("*.jpg"))  # cached on disk
    (photo_dir / "A.JPG").unlink()  # only the disk cache can serve the second request
    second = pool.run(thumbnail_task, it, photo_dir, cache_dir, key, 160)
    assert second.state is PreviewState.READY and second.thumb is not None
    assert list(photo_dir.iterdir()) == []  # nothing was ever written next to the photos


def test_thumbnail_task_reports_failures(pool: DecodePool, photo_dir: Path, tmp_path: Path) -> None:
    (photo_dir / "B.JPG").write_bytes(b"not a jpeg")
    (it,) = scan_folder(photo_dir)
    res = pool.run(thumbnail_task, it, photo_dir, str(tmp_path / "c"), "k" * 40, 160)
    assert res.state is PreviewState.ERROR and res.thumb is None and res.failure is not None


def test_metadata_task(pool: DecodePool, photo_dir: Path) -> None:
    write_jpeg(photo_dir / "C.JPG", 300, 200, exif=ExifInfo(orientation=6))
    (it,) = scan_folder(photo_dir)
    meta, fp = pool.run(metadata_task, it, photo_dir)
    assert meta.orientation == 6
    assert fp.value


def test_falls_back_to_threads_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAICA_NO_PROCESS_POOL", "1")
    p = DecodePool(processes=1)
    assert not p.active
    assert p.run(os.getpid) == os.getpid()


def test_packed_pixels_are_qt_rgb32(qapp) -> None:  # noqa: ANN001
    from PIL import Image

    from laica.imaging.decode_pool import pack_rgb32
    from laica.ui.qt_util import packed_to_qimage

    img = Image.new("RGB", (3, 2), (10, 20, 30))
    q = packed_to_qimage(pack_rgb32(img))
    assert (q.width(), q.height()) == (3, 2)
    assert q.pixel(2, 1) == 0xFF0A141E


def test_descriptor_batch_task(tmp_path: Path) -> None:
    """Feature 003 (T016): descriptors from cached thumbnails; unreadable photos give None."""
    from laica.core.similarity import Descriptor
    from laica.imaging.decode_pool import descriptor_batch_task, descriptor_signature
    from tests.helpers.files import item_from_files
    from tests.helpers.scenes import scene

    folder = tmp_path / "shoot"
    folder.mkdir()
    scene("bird", 1).save(folder / "good.jpg", quality=90)
    (folder / "bad.jpg").write_bytes(b"\xff\xd8broken")
    good, bad = item_from_files(folder, "good"), item_from_files(folder, "bad")
    rows = descriptor_batch_task([good, bad], folder, str(tmp_path / "cache"))
    assert [r[0] for r in rows] == ["good", "bad"]
    assert rows[0][1] == descriptor_signature(good)
    assert isinstance(Descriptor.from_bytes(rows[0][2] or b""), Descriptor)
    assert rows[1][2] is None
    # The thumbnail was cached: a second run gives the same descriptor.
    assert descriptor_batch_task([good], folder, str(tmp_path / "cache"))[0][2] == rows[0][2]


def test_no_cache_dir_keeps_everything_in_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Feature 013 (research A6): anonymous sessions pass no cache directory; nothing is written."""
    from laica.imaging.decode_pool import descriptor_batch_task
    from tests.helpers.files import item_from_files
    from tests.helpers.scenes import scene

    cache_root = tmp_path / "cache"
    monkeypatch.setenv("LAICA_CACHE_DIR", str(cache_root))
    folder = tmp_path / "shoot"
    folder.mkdir()
    scene("bird", 1).save(folder / "good.jpg", quality=90)
    good = item_from_files(folder, "good")
    src = good.preview_source
    key = cache_key(folder / src.name, src.size_bytes, src.mtime_ns)
    res = thumbnail_task(good, folder, None, key, 160)
    assert res.state is PreviewState.READY and res.thumb is not None
    assert descriptor_batch_task([good], folder, None)[0][2] is not None
    assert not cache_root.exists() or not any(cache_root.rglob("*"))
    assert sorted(p.name for p in folder.iterdir()) == ["good.jpg"]


def test_workers_end_when_laica_is_killed(tmp_path: Path) -> None:
    """A crash or forced quit of LAICA must not leave worker processes behind (feature 014)."""
    import signal
    import subprocess
    import sys
    import time

    script = tmp_path / "parent.py"
    script.write_text(
        "import os, sys, time\n"
        "from laica.imaging.decode_pool import DecodePool\n"
        "if __name__ == '__main__':\n"
        "    pool = DecodePool(processes=1)\n"
        "    print(pool.run(os.getpid), flush=True)\n"
        "    time.sleep(60)\n")
    parent = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True)
    assert parent.stdout is not None
    worker = int(parent.stdout.readline())
    assert worker != parent.pid
    parent.kill()  # SIGKILL / TerminateProcess: no clean shutdown
    parent.wait(5)
    deadline = time.time() + 10
    while time.time() < deadline:
        if not _alive(worker):
            return
        time.sleep(0.1)
    os.kill(worker, signal.SIGTERM)
    raise AssertionError("the worker outlived LAICA")


def _alive(pid: int) -> bool:
    import subprocess
    import sys

    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_anonymous_thumbnails_live_in_the_dataset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Feature 013 (revised): thumbnails are kept inside the dataset file, read once from the photo
    drive, and nothing goes to the cache folder; a deleted dataset is never re-created."""
    from laica.core import anonymous
    from tests.helpers.files import item_from_files
    from tests.helpers.scenes import scene

    cache_root = tmp_path / "cache"
    monkeypatch.setenv("LAICA_CACHE_DIR", str(cache_root))
    folder = tmp_path / "shoot"
    folder.mkdir()
    scene("bird", 1).save(folder / "good.jpg", quality=90)
    good = item_from_files(folder, "good")
    src = good.preview_source
    key = cache_key(folder / src.name, src.size_bytes, src.mtime_ns)
    dataset = tmp_path / "vault" / "d.laica"
    anonymous.create_dataset(dataset, folder)
    spec = anonymous.THUMB_PREFIX + str(dataset)
    assert thumbnail_task(good, folder, spec, key, 160).thumb is not None
    (folder / "good.jpg").unlink()  # only the dataset can serve the second request
    again = thumbnail_task(good, folder, spec, key, 160)
    assert again.state is PreviewState.READY and again.thumb is not None
    assert not cache_root.exists() or not any(cache_root.rglob("*"))
    assert sorted(p.name for p in dataset.parent.iterdir()) == [dataset.name]
    anonymous.delete_dataset(dataset)
    from PIL import Image

    from laica.imaging.thumbnail_cache import DatasetThumbCache

    DatasetThumbCache(dataset).put("k", Image.new("RGB", (8, 8)))
    assert not dataset.exists()
