"""Optional full RAW processing (T064): FR-010d, research R15."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from laica.imaging.raw_develop import DevelopResult, RawDeveloper
from tests.helpers.files import hash_tree
from tests.helpers.raw_fixtures import make_dng


def _wait(results: list, n: int = 1, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while len(results) < n and time.monotonic() < deadline:
        time.sleep(0.05)


def test_develops_full_size_without_writing(photo_dir: Path) -> None:
    path = make_dng(photo_dir / "R.DNG", width=600, height=400, preview_size=(160, 107))
    before = hash_tree(photo_dir)
    results: list[DevelopResult] = []
    dev = RawDeveloper()
    try:
        dev.request("r", path, results.append)
        _wait(results)
    finally:
        dev.shutdown()
    assert len(results) == 1
    res = results[0]
    assert res.ok, res.error
    assert res.image is not None
    assert (res.image.width, res.image.height) == (600, 400)
    assert hash_tree(photo_dir) == before


def test_cancel_and_restart(photo_dir: Path) -> None:
    path = make_dng(photo_dir / "R.DNG", width=600, height=400)
    results: list[DevelopResult] = []
    dev = RawDeveloper()
    try:
        dev.request("a", path, results.append)
        dev.cancel()  # terminates the worker
        assert not dev.busy
        dev.request("b", path, results.append)
        _wait(results)
    finally:
        dev.shutdown()
    assert [r.key for r in results] == ["b"]
    assert results[0].ok


def test_new_request_replaces_previous(photo_dir: Path) -> None:
    p1 = make_dng(photo_dir / "A.DNG", width=600, height=400)
    p2 = make_dng(photo_dir / "B.DNG", width=300, height=200)
    results: list[DevelopResult] = []
    lock = threading.Lock()

    def collect(r: DevelopResult) -> None:
        with lock:
            results.append(r)

    dev = RawDeveloper()
    try:
        dev.request("a", p1, collect)
        dev.request("b", p2, collect)
        _wait(results)
        time.sleep(0.3)
    finally:
        dev.shutdown()
    assert [r.key for r in results] == ["b"]


def test_failure_is_reported(photo_dir: Path) -> None:
    bad = photo_dir / "BAD.DNG"
    bad.write_bytes(b"not a raw file")
    results: list[DevelopResult] = []
    dev = RawDeveloper()
    try:
        dev.request("bad", bad, results.append)
        _wait(results)
    finally:
        dev.shutdown()
    assert len(results) == 1 and not results[0].ok
