"""Restore marks for a moved and partly renamed folder (T038): quickstart V24/V25."""

from __future__ import annotations

import shutil
from pathlib import Path

from laica.core.fingerprint import fingerprint
from laica.core.history import DecisionHistory, mark_change, rating_change
from laica.core.metadata import read_metadata
from laica.core.models import Mark, RestoreDecision
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.tools.make_sample_folder import make_sample_folder


def _open(store: SessionStore, folder: Path):
    session = store.open(folder, scan_folder(folder))
    for it in session.items:
        meta = read_metadata(it, folder)
        fp = fingerprint(meta, it)
        it.fingerprint, it.capture_time = fp.value, meta.capture_time
        store.save_metadata(folder, it.base_key, meta, fp, it.largest_image_size)
    return session


def test_restore_after_copy_and_rename(tmp_path: Path) -> None:
    src = make_sample_folder(tmp_path / "card", pairs=8, raw_only=1, jpeg_only=1, sidecars=2, size=(160, 107))
    store = SessionStore(tmp_path / "s.sqlite3")
    s1 = _open(store, src)
    h1 = DecisionHistory(store, s1)
    h1.apply(mark_change(s1, ["img_1000", "img_1001"], Mark.KEEP))
    h1.apply(mark_change(s1, ["img_1002"], Mark.REJECT))
    h1.apply(rating_change(s1, ["img_1001"], 4))

    dst = tmp_path / "disk" / "shoot"
    shutil.copytree(src, dst)
    for ext in (".JPG", ".DNG"):
        (dst / f"IMG_1001{ext}").rename(dst / f"Renamed_A{ext}")
        (dst / f"IMG_1002{ext}").rename(dst / f"Renamed_B{ext}")

    s2 = _open(store, dst)
    match = store.find_session_match(dst, s2.items)
    assert match is not None
    assert match.matched["renamed_a"] == "img_1001"
    change = store.apply_restore(dst, match)
    h2 = DecisionHistory(store, s2)
    h2.record(change)
    assert (s2.item("img_1000").mark, s2.item("img_1000").rating) == (Mark.KEEP, 0)
    assert (s2.item("renamed_a").mark, s2.item("renamed_a").rating) == (Mark.KEEP, 4)
    assert s2.item("renamed_b").mark is Mark.REJECT
    assert s2.restore_decision is RestoreDecision.RESTORED

    h2.undo()  # one step reverts the whole restore
    assert all(it.mark is Mark.NONE and it.rating == 0 for it in s2.items)
    assert store.stored_marks(dst)["renamed_a"] == (Mark.NONE, 0)
    assert s2.restore_decision is RestoreDecision.NONE
    store.close()


def test_start_fresh_is_remembered(tmp_path: Path) -> None:
    src = make_sample_folder(tmp_path / "card", pairs=4, raw_only=0, jpeg_only=0, sidecars=0, size=(160, 107))
    store = SessionStore(tmp_path / "s.sqlite3")
    s1 = _open(store, src)
    DecisionHistory(store, s1).apply(mark_change(s1, ["img_1000"], Mark.KEEP))
    dst = tmp_path / "copy"
    shutil.copytree(src, dst)
    s2 = _open(store, dst)
    assert store.find_session_match(dst, s2.items) is not None
    store.set_restore_decision(dst, RestoreDecision.DECLINED)
    s3 = _open(store, dst)
    assert store.find_session_match(dst, s3.items) is None
    assert all(it.mark is Mark.NONE for it in s3.items)
    store.close()
