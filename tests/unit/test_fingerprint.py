"""Photo fingerprints and matching (T035): research R16, FR-017a."""

from __future__ import annotations

from datetime import datetime

from laica.core.fingerprint import fingerprint, match_items
from laica.core.models import FileRole, ImageFile, Item, ItemMetadata, Mark, StoredItem

T = datetime(2026, 5, 17, 14, 30, 5, 420000)


def _item(key: str, size: int = 1000) -> Item:
    return Item(base_key=key, display_name=key.upper(), files=[ImageFile(f"{key.upper()}.JPG", FileRole.JPEG, size, 1)])


def _meta(t: datetime | None = T, serial: str | None = "SN1", subsec: str | None = "42",
          count: str | None = None, fallback: bool = False) -> ItemMetadata:
    return ItemMetadata(capture_time=t, is_fallback=fallback, make="Cam", model="One",
                        body_serial=serial, subsec=subsec, shutter_count=count)


def test_stable_and_sensitive() -> None:
    a = fingerprint(_meta(), _item("a"))
    assert a == fingerprint(_meta(), _item("renamed"))  # name is not part of the EXIF fingerprint
    assert not a.is_fallback
    assert a != fingerprint(_meta(serial="SN2"), _item("a"))
    assert a != fingerprint(_meta(subsec="43"), _item("a"))
    assert a != fingerprint(_meta(count="17"), _item("a"))
    assert len(a.value) == 64


def test_fallback_without_capture_time() -> None:
    fp = fingerprint(_meta(t=datetime(2026, 1, 1), fallback=True), _item("a", size=500))
    assert fp.is_fallback
    assert fp == fingerprint(_meta(t=None, fallback=True), _item("a", size=500))
    assert fp != fingerprint(_meta(t=None, fallback=True), _item("a", size=999))  # size is part of it
    assert fp != fingerprint(_meta(fallback=True), _item("b", size=500))


def _stored(key: str, fp: str, t: datetime | None = T, fallback: bool = False, size: int | None = None,
            mark: Mark = Mark.KEEP, rating: int = 0) -> StoredItem:
    return StoredItem(key, fp, fallback, size, t, mark, rating)


def _with_fp(it: Item, meta: ItemMetadata) -> Item:
    fp = fingerprint(meta, it)
    it.fingerprint, it.fingerprint_is_fallback, it.capture_time = fp.value, fp.is_fallback, meta.capture_time
    return it


def test_renamed_files_still_match() -> None:
    new = [_with_fp(_item("dsc_0001"), _meta(subsec="01")), _with_fp(_item("dsc_0002"), _meta(subsec="02"))]
    old = [
        _stored("img_9001", fingerprint(_meta(subsec="01"), _item("x")).value),
        _stored("img_9002", fingerprint(_meta(subsec="02"), _item("x")).value),
    ]
    assert match_items(new, old) == {"dsc_0001": "img_9001", "dsc_0002": "img_9002"}


def test_duplicate_fingerprints_paired_by_name_then_order() -> None:
    meta = _meta(subsec=None)  # a burst without sub-seconds: identical fingerprints
    fp = fingerprint(meta, _item("x")).value
    new = [_with_fp(_item(k), meta) for k in ("b", "a", "c")]
    old = [_stored("c", fp), _stored("z1", fp), _stored("z2", fp)]
    result = match_items(new, old)
    assert result["c"] == "c"
    assert {result["a"], result["b"]} == {"z1", "z2"}
    assert result == match_items(list(reversed(new)), list(reversed(old)))  # deterministic


def test_fallback_requires_size_match() -> None:
    meta = _meta(t=None, fallback=True)
    it = _with_fp(_item("a", size=500), meta)
    fp = it.fingerprint
    assert fp is not None
    assert match_items([it], [_stored("a", fp, fallback=True, size=500)]) == {"a": "a"}
    assert match_items([it], [_stored("a", fp, fallback=True, size=501)]) == {}
