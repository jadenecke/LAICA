"""Moved-folder matching in the store (T036): FR-017b/c, research R16."""

from __future__ import annotations

import shutil
from datetime import datetime, timedelta
from pathlib import Path

from laica.core.fingerprint import fingerprint
from laica.core.metadata import read_metadata
from laica.core.models import Mark, RestoreDecision
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.raw_fixtures import ExifInfo, write_jpeg


def _make(folder: Path, n: int, start: int = 0) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(start, start + n):
        t = datetime(2026, 6, 1, 9, 0, 0) + timedelta(seconds=i)
        write_jpeg(folder / f"IMG_{i:04d}.JPG", 64, 48, exif=ExifInfo(capture_time=t, subsec="10"))


def _open_with_fps(store: SessionStore, folder: Path):
    session = store.open(folder, scan_folder(folder))
    for it in session.items:
        meta = read_metadata(it, folder)
        fp = fingerprint(meta, it)
        it.fingerprint, it.fingerprint_is_fallback = fp.value, fp.is_fallback
        it.capture_time = meta.capture_time
        store.save_metadata(folder, it.base_key, meta, fp, it.largest_image_size)
    return session


def _cull(store: SessionStore, folder: Path) -> None:
    store.set_mark(folder, ["img_0000", "img_0001"], Mark.KEEP)
    store.set_mark(folder, ["img_0002"], Mark.REJECT)
    store.set_rating(folder, ["img_0000"], 5)


def test_match_offered_at_threshold(store: SessionStore, tmp_path: Path) -> None:
    src = tmp_path / "card"
    _make(src, 20)
    _open_with_fps(store, src)
    _cull(store, src)
    dst = tmp_path / "disk"
    shutil.copytree(src, dst)
    _make(dst, 2, start=100)  # 20 of 22 match = 0.909 ≥ 0.90
    session = _open_with_fps(store, dst)
    match = store.find_session_match(dst, session.items)
    assert match is not None
    assert match.match_ratio >= 0.90
    assert len(match.matched) == 20
    assert match.source_folder == store.key(src)


def test_no_match_below_threshold(store: SessionStore, tmp_path: Path) -> None:
    src = tmp_path / "card"
    _make(src, 10)
    _open_with_fps(store, src)
    _cull(store, src)
    dst = tmp_path / "disk"
    shutil.copytree(src, dst)
    _make(dst, 2, start=100)  # 10 of 12 = 0.83
    session = _open_with_fps(store, dst)
    assert store.find_session_match(dst, session.items) is None


def test_no_match_after_decision(store: SessionStore, tmp_path: Path) -> None:
    src = tmp_path / "card"
    _make(src, 5)
    _open_with_fps(store, src)
    _cull(store, src)
    dst = tmp_path / "disk"
    shutil.copytree(src, dst)
    session = _open_with_fps(store, dst)
    store.set_restore_decision(dst, RestoreDecision.DECLINED)
    assert store.find_session_match(dst, session.items) is None
    store.set_restore_decision(dst, RestoreDecision.RESTORED)
    assert store.find_session_match(dst, session.items) is None


def test_source_without_decisions_is_not_offered(store: SessionStore, tmp_path: Path) -> None:
    src = tmp_path / "card"
    _make(src, 5)
    _open_with_fps(store, src)  # opened but never culled
    dst = tmp_path / "disk"
    shutil.copytree(src, dst)
    session = _open_with_fps(store, dst)
    assert store.find_session_match(dst, session.items) is None


def test_apply_restore_only_touches_untouched_items(store: SessionStore, tmp_path: Path) -> None:
    src = tmp_path / "card"
    _make(src, 5)
    _open_with_fps(store, src)
    _cull(store, src)
    dst = tmp_path / "disk"
    shutil.copytree(src, dst)
    session = _open_with_fps(store, dst)
    store.set_mark(dst, ["img_0001"], Mark.REJECT)  # the user already decided here
    match = store.find_session_match(dst, session.items)
    assert match is not None
    change = store.apply_restore(dst, match)
    marks = store.stored_marks(dst)
    assert marks["img_0000"] == (Mark.KEEP, 5)
    assert marks["img_0001"] == (Mark.REJECT, 0)  # not overwritten
    assert marks["img_0002"] == (Mark.REJECT, 0)
    assert "img_0001" not in change.item_keys
    reopened = store.open(dst, scan_folder(dst))
    assert reopened.restore_decision is RestoreDecision.RESTORED
    assert reopened.restored_from == store.key(src)
