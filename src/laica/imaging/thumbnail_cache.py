"""Thumbnail caching (research R7).

* ``ByteLRU``: a thread-safe LRU bounded by an approximate byte size (used for decoded images).
* ``ThumbnailCache``: 512 px JPEG thumbnails on disk in the per-user cache directory, keyed by
  absolute path, size and modification time. Nothing is ever written to the photo folder.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import sqlite3
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import TypeVar

from PIL import Image

THUMB_EDGE = 512
DEFAULT_MEMORY_BYTES = 256 * 1024 * 1024

K = TypeVar("K")
V = TypeVar("V")


class ByteLRU[K, V]:
    def __init__(self, capacity_bytes: int, sizeof: Callable[[V], int]) -> None:
        self.capacity = capacity_bytes
        self._sizeof = sizeof
        self._data: OrderedDict[K, tuple[V, int]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get(self, key: K) -> V | None:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            self._data.move_to_end(key)
            return entry[0]

    def put(self, key: K, value: V) -> None:
        size = self._sizeof(value)
        with self._lock:
            old = self._data.pop(key, None)
            if old is not None:
                self._bytes -= old[1]
            self._data[key] = (value, size)
            self._bytes += size
            while self._bytes > self.capacity and len(self._data) > 1:
                _, (_, s) = self._data.popitem(last=False)
                self._bytes -= s

    def discard(self, key: K) -> None:
        with self._lock:
            old = self._data.pop(key, None)
            if old is not None:
                self._bytes -= old[1]

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._bytes = 0

    def __contains__(self, key: object) -> bool:
        with self._lock:
            return key in self._data

    def __len__(self) -> int:
        return len(self._data)

    @property
    def bytes(self) -> int:
        return self._bytes


def pil_bytes(img: Image.Image) -> int:
    return img.width * img.height * len(img.getbands())


def cache_key(path: Path, size: int, mtime_ns: int) -> str:
    raw = f"{Path(path).resolve()}|{size}|{mtime_ns}".encode()
    return hashlib.sha1(raw).hexdigest()  # noqa: S324 - not security relevant


def _jpeg(img: Image.Image) -> tuple[Image.Image, bytes]:
    if max(img.size) > THUMB_EDGE:
        img = img.copy()
        img.thumbnail((THUMB_EDGE, THUMB_EDGE), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return img, buf.getvalue()


class DatasetThumbCache:
    """Feature 013: the thumbnails of an anonymous session, inside its dataset file (one file;
    nothing in LAICA's cache folder). Every call opens and closes its own short connection, so no
    worker process keeps the dataset open (it can be closed, moved or deleted at any time);
    SQLite's locking makes it safe from several processes."""

    def __init__(self, dataset: Path) -> None:
        self.dataset = Path(dataset)

    @contextlib.contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        from laica.core.anonymous import THUMB_SCHEMA

        # mode=rw: never creates the file (a dataset deleted meanwhile must stay deleted)
        conn = sqlite3.connect(f"{self.dataset.resolve().as_uri()}?mode=rw", uri=True, isolation_level=None,
                               timeout=30)
        try:
            conn.execute("PRAGMA journal_mode=DELETE")
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute(THUMB_SCHEMA)
            yield conn
        finally:
            conn.close()

    def get(self, key: str) -> Image.Image | None:
        if not self.dataset.is_file():
            return None
        try:
            with self._db() as db:
                row = db.execute("SELECT jpeg FROM dataset_thumb WHERE key=?", (key,)).fetchone()
        except sqlite3.Error:
            return None
        if row is None:
            return None
        try:
            with Image.open(io.BytesIO(row[0])) as im:
                return im.convert("RGB")
        except OSError:
            return None

    def put(self, key: str, img: Image.Image) -> None:
        if not self.dataset.is_file():
            return  # the dataset was closed or deleted meanwhile: keep nothing anywhere
        _img, data = _jpeg(img)
        with contextlib.suppress(sqlite3.Error), self._db() as db:
            db.execute("INSERT OR REPLACE INTO dataset_thumb(key, jpeg) VALUES (?,?)", (key, data))

    def discard(self, keys: Iterable[str]) -> int:
        if not self.dataset.is_file():
            return 0
        with contextlib.suppress(sqlite3.Error), self._db() as db:
            return sum(db.execute("DELETE FROM dataset_thumb WHERE key=?", (k,)).rowcount for k in keys)
        return 0


class ThumbnailCache:
    """Disk cache of 512 px JPEG thumbnails plus an in-memory LRU of decoded images."""

    def __init__(self, directory: Path, memory_bytes: int = DEFAULT_MEMORY_BYTES) -> None:
        self.directory = Path(directory) / "thumbs-v1"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.memory: ByteLRU[str, Image.Image] = ByteLRU(memory_bytes, pil_bytes)

    def _path(self, key: str) -> Path:
        return self.directory / key[:2] / f"{key}.jpg"

    def get(self, key: str) -> Image.Image | None:
        img = self.memory.get(key)
        if img is not None:
            return img
        p = self._path(key)
        try:
            with Image.open(p) as im:
                img = im.convert("RGB")
        except (FileNotFoundError, OSError):
            return None
        self.memory.put(key, img)
        return img

    def discard(self, keys: Iterable[str]) -> int:
        """Delete cached thumbnails (memory and disk; this cache's own directory only)."""
        count = 0
        for key in keys:
            self.memory.discard(key)
            with contextlib.suppress(OSError):
                os.unlink(self._path(key))
                count += 1
        return count

    def put(self, key: str, img: Image.Image) -> None:
        if max(img.size) > THUMB_EDGE:
            img = img.copy()
            img.thumbnail((THUMB_EDGE, THUMB_EDGE), Image.Resampling.LANCZOS)
        self.memory.put(key, img)
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        # Atomic write inside our own cache directory.
        fd, tmp = tempfile.mkstemp(dir=p.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(buf.getvalue())
            os.replace(tmp, p)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
