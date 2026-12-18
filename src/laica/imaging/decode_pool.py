"""Process pool for gallery decoding and metadata reads (research R6, FR-030).

Decoding mostly releases the GIL, but a cold folder load also runs a lot of pure-Python code
(EXIF parsing, fingerprints, image bookkeeping). On worker threads that code competes with the
GUI thread for the interpreter and stalls painting. Here it runs in separate processes; the
scheduler's worker threads only wait for the result, so priorities and cancellation stay in
``JobScheduler``.

The pool uses the ``spawn`` start method on every platform (fork is unsafe with Qt threads) and
is shared by all windows of the process. If the pool cannot start or breaks, work falls back to
running in the calling thread, so nothing is lost.

The task functions are module-level and import no Qt. `LAICA_NO_PROCESS_POOL=1` disables the pool
(everything then runs on threads); `LAICA_DECODE_PROCESSES=n` overrides its size.
"""

from __future__ import annotations

import atexit
import contextlib
import logging
import multiprocessing as mp
import os
import sys
import threading
from collections.abc import Callable
from concurrent.futures import CancelledError, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from PIL import Image

from laica.core.anonymous import THUMB_PREFIX
from laica.core.fingerprint import fingerprint
from laica.core.metadata import read_exposure, read_metadata
from laica.core.models import ExposureInfo, FileRole, Fingerprint, Item, ItemMetadata, PreviewState
from laica.core.similarity import compute_descriptor
from laica.imaging.previews import PreviewFailure, load_preview
from laica.imaging.thumbnail_cache import THUMB_EDGE, DatasetThumbCache, ThumbnailCache, cache_key

T = TypeVar("T")
log = logging.getLogger(__name__)


# --------------------------------------------------------------------------------------------
# Tasks (run in a worker process, or in the calling thread as a fallback)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PackedImage:
    """Pixels in Qt's ``Format_RGB32`` layout (0xffRRGGBB words in native byte order).

    The GUI process wraps these bytes in a ``QImage`` without converting anything, so its own
    share of the work per thumbnail stays tiny.
    """

    width: int
    height: int
    data: bytes


@dataclass
class ThumbnailResult:
    state: PreviewState
    thumb: PackedImage | None  # at most THUMB_EDGE, for the large-view placeholder
    display: PackedImage | None  # pre-scaled to the gallery cell size
    failure: PreviewFailure | None


_caches: dict[str, ThumbnailCache] = {}
_datasets: dict[str, DatasetThumbCache] = {}


class _NoDiskCache:
    """Feature 013 (research A6): anonymous sessions keep thumbnails in memory only; the workers
    then never read or write a disk cache."""

    def get(self, _key: str) -> None:
        return None

    def put(self, _key: str, _img: Image.Image) -> None:
        return None


_NO_DISK = _NoDiskCache()


def _cache(directory: str | None) -> ThumbnailCache | DatasetThumbCache | _NoDiskCache:
    if directory is None:
        return _NO_DISK
    if directory.startswith(THUMB_PREFIX):  # feature 013: thumbnails inside an anonymous dataset
        dataset = _datasets.get(directory)
        if dataset is None:
            dataset = _datasets[directory] = DatasetThumbCache(Path(directory[len(THUMB_PREFIX):]))
        return dataset
    cache = _caches.get(directory)
    if cache is None:
        # Disk cache only: the GUI process keeps the in-memory copies.
        cache = _caches[directory] = ThumbnailCache(Path(directory), memory_bytes=0)
    return cache


_RGB32_RAW = "BGRA" if sys.byteorder == "little" else "ARGB"


def pack_rgb32(img: Image.Image) -> PackedImage:
    data = img.convert("RGBA").tobytes("raw", _RGB32_RAW)  # alpha 0xff, as RGB32 requires
    return PackedImage(img.width, img.height, data)


def _display_copy(img: Image.Image, box: int) -> PackedImage:
    small = img.copy()
    small.thumbnail((box, box), Image.Resampling.BILINEAR, reducing_gap=2.0)
    return pack_rgb32(small)


def thumbnail_task(item: Item, folder: Path, cache_dir: str | None, key: str, box: int) -> ThumbnailResult:
    """Disk-cache lookup, otherwise decode and cache; plus a display-size copy."""
    cache = _cache(cache_dir)
    img = cache.get(key)
    if img is None:
        res = load_preview(item, folder, THUMB_EDGE)
        if isinstance(res, PreviewFailure):
            return ThumbnailResult(res.state, None, None, res)
        img = res.image
        cache.put(key, img)
    return ThumbnailResult(PreviewState.READY, pack_rgb32(img), _display_copy(img, box), None)


def metadata_task(item: Item, folder: Path) -> tuple[ItemMetadata, Fingerprint]:
    """Metadata plus the photo fingerprint (FR-017a)."""
    meta = read_metadata(item, folder)
    return meta, fingerprint(meta, item)


def metadata_batch_task(
    items: list[Item], folder: Path
) -> list[tuple[str, tuple[ItemMetadata, Fingerprint]]]:
    """``metadata_task`` for several items in one round trip (fewer, larger messages)."""
    return [(it.base_key, metadata_task(it, folder)) for it in items]


def exposure_task(item: Item, folder: Path) -> ExposureInfo:
    """Lens and exposure data for the large view's information panel (feature 002 US4)."""
    return read_exposure(item, folder)


def descriptor_signature(item: Item) -> str:
    """data-model.md Descriptor.signature: primary file name, size and mtime."""
    src = item.preview_source
    return f"{src.name}:{src.size_bytes}:{src.mtime_ns}"


def _pixel_hash(path: Path, role: FileRole) -> str | None:
    """SHA-256 of the stored image data (feature 015): a JPEG's decoded pixels, a RAW file's sensor
    data. Names, file dates and metadata do not enter it; orientation is not applied."""
    import hashlib

    try:
        if role is FileRole.RAW:
            import rawpy

            with rawpy.imread(str(path)) as raw:
                data = raw.raw_image_visible
                head = f"raw:{data.shape}:{data.dtype}".encode()
                return hashlib.sha256(head + data.tobytes()).hexdigest()
        with Image.open(path) as im:
            im.load()
            head = f"jpeg:{im.mode}:{im.size}".encode()
            return hashlib.sha256(head + im.tobytes()).hexdigest()
    except Exception:  # noqa: BLE001 - unreadable: never counted as a duplicate
        return None


def content_hash_task(items: list[Item], folder: Path) -> list[tuple[str, str, str, str | None]]:
    """``(item key, signature, kind, hash)`` for each photo's first RAW and first JPEG (feature 015,
    contracts/duplicates.md). Only called for candidates: it reads the whole files."""
    out: list[tuple[str, str, str, str | None]] = []
    for it in items:
        for kind, files in (("raw", it.raw_files), ("jpeg", it.jpeg_files)):
            if files:
                out.append((it.base_key, it.signature, kind, _pixel_hash(folder / files[0].name, files[0].role)))
    return out


def descriptor_batch_task(
    items: list[Item], folder: Path, cache_dir: str | None
) -> list[tuple[str, str, bytes | None]]:
    """Similarity descriptors (feature 003, research G4) from the cached 512 px thumbnails.

    A thumbnail that is not cached yet is generated (and cached) first. Returns
    ``(item key, signature, descriptor bytes)`` per item; ``None`` if the photo cannot be read.
    Never raises for a single item.
    """
    cache = _cache(cache_dir)
    out: list[tuple[str, str, bytes | None]] = []
    for it in items:
        sig = descriptor_signature(it)
        try:
            src = it.preview_source
            key = cache_key(folder / src.name, src.size_bytes, src.mtime_ns)
            img = cache.get(key)
            if img is None:
                res = load_preview(it, folder, THUMB_EDGE)
                if isinstance(res, PreviewFailure):
                    out.append((it.base_key, sig, None))
                    continue
                img = res.image
                cache.put(key, img)
            out.append((it.base_key, sig, compute_descriptor(img).to_bytes()))  # thumbnails are upright
        except Exception:  # noqa: BLE001 - one bad file must not fail the batch
            log.debug("descriptor failed for %s", it.base_key, exc_info=True)
            out.append((it.base_key, sig, None))
    return out


def panorama_pair_task(
    pairs: list[tuple[Item, Item]], folder: Path, cache_dir: str | None
) -> list[tuple[str, str, str, str, float, float, float]]:
    """Shift between neighbouring photos (feature 004, research T6) from the cached thumbnails.

    Returns ``(a, b, signature a, signature b, dx, dy, peak)`` per pair; a pair that cannot be
    read gets peak 0 (uncertain). Never raises for a single pair.
    """
    from laica.core.panorama import measure_shift, to_grey

    cache = _cache(cache_dir)
    greys: dict[str, Any] = {}

    def grey(it: Item) -> Any:
        if it.base_key not in greys:
            src = it.preview_source
            key = cache_key(folder / src.name, src.size_bytes, src.mtime_ns)
            img = cache.get(key)
            if img is None:
                res = load_preview(it, folder, THUMB_EDGE)
                if isinstance(res, PreviewFailure):
                    greys[it.base_key] = None
                    return None
                img = res.image
                cache.put(key, img)
            greys[it.base_key] = to_grey(img)  # thumbnails are upright
        return greys[it.base_key]

    out: list[tuple[str, str, str, str, float, float, float]] = []
    for a, b in pairs:
        try:
            ga, gb = grey(a), grey(b)
            if ga is None or gb is None:
                out.append((a.base_key, b.base_key, a.signature, b.signature, 0.0, 0.0, 0.0))
                continue
            sh = measure_shift(ga, gb)
            out.append((a.base_key, b.base_key, a.signature, b.signature, sh.dx, sh.dy, sh.peak))
        except Exception:  # noqa: BLE001 - one bad pair must not fail the batch
            log.debug("panorama pair failed for %s / %s", a.base_key, b.base_key, exc_info=True)
            out.append((a.base_key, b.base_key, a.signature, b.signature, 0.0, 0.0, 0.0))
    return out


def face_batch_task(items: list[Item], folder: Path) -> list[tuple[str, str, list[Any] | None]]:
    """Faces of several photos (feature 005, research F3): ``(item key, signature, faces)`` per
    item, ``faces`` ``None`` if the photo cannot be read. Never raises for a single item.

    Runs in the decode-pool workers; the models are loaded once per process.
    """
    from laica.imaging.face_models import DETECT_EDGE, analyse

    out: list[tuple[str, str, list[Any] | None]] = []
    for it in items:
        try:
            res = load_preview(it, folder, DETECT_EDGE)
            if isinstance(res, PreviewFailure):
                out.append((it.base_key, it.signature, None))
                continue
            out.append((it.base_key, it.signature, analyse(res.image)))
        except Exception:  # noqa: BLE001 - one bad photo must not fail the batch
            log.debug("face analysis failed for %s", it.base_key, exc_info=True)
            out.append((it.base_key, it.signature, None))
    return out


def quality_batch_task(items: list[Item], folder: Path) -> list[tuple[str, str, bytes | None]]:
    """Quality measurements of several photos (feature 006, research R1): ``(item key, signature,
    packed measurement)`` per item; ``None`` if the photo cannot be read. Never raises for one item.
    """
    import numpy as np

    from laica.core.quality import QUALITY_EDGE, measure, pack

    out: list[tuple[str, str, bytes | None]] = []
    for it in items:
        try:
            res = load_preview(it, folder, QUALITY_EDGE)
            if isinstance(res, PreviewFailure):
                out.append((it.base_key, it.signature, None))
                continue
            grey = np.asarray(res.image.convert("L"), dtype=np.float32) / 255.0
            out.append((it.base_key, it.signature, pack(measure(grey))))
        except Exception:  # noqa: BLE001 - one bad photo must not fail the batch
            log.debug("quality measurement failed for %s", it.base_key, exc_info=True)
            out.append((it.base_key, it.signature, None))
    return out


def subject_batch_task(items: list[Item], folder: Path, gpu: bool = True) -> list[tuple[str, str, bytes | None]]:
    """Named objects and main subject of several photos (feature 007, research R3): ``(item key,
    signature, packed SubjectInfo)`` per item; ``None`` if the photo cannot be read. Never raises
    for one item. Uses the same 1,600 px preview as the quality pass."""
    from laica.core.quality import QUALITY_EDGE
    from laica.core.subjects import pack
    from laica.imaging import subject_models

    out: list[tuple[str, str, bytes | None]] = []
    for it in items:
        try:
            res = load_preview(it, folder, QUALITY_EDGE)
            if isinstance(res, PreviewFailure):
                out.append((it.base_key, it.signature, None))
                continue
            out.append((it.base_key, it.signature, pack(subject_models.analyse(res.image, gpu))))
        except Exception:  # noqa: BLE001 - one bad photo must not fail the batch
            log.debug("subject analysis failed for %s", it.base_key, exc_info=True)
            out.append((it.base_key, it.signature, None))
    return out


DESCRIPTION_EDGE = 1024  # long edge of the preview the description models see (feature 010)


DescribePart = str  # "all", "vector" (first pass) or "caption" (second pass)


def description_batch_task(items: list[Item], folder: Path, workers: int = 1, part: DescribePart = "all"
                           ) -> list[tuple[str, str, bytes | None, str | None, str | None]]:
    """Image vector and / or sentences of several photos (feature 010, research R4; two passes,
    feature 011): ``(item key, signature, packed vector, caption, detail)`` per item, in order.

    ``part`` "vector" gives the vector only (caption and detail ``None``), "caption" the
    sentences only (vector ``None``), "all" both. A photo that cannot be read or whose model fails
    gives ``None`` for everything it was asked for. Never raises for one item. Runs in the
    analysis process; ``workers`` threads share the photos (each on one core: more while the user
    is idle, ui/descriptions.py)."""
    import laica.imaging.description_models as description_models
    from laica.core.descriptions import pack

    def one(it: Item) -> tuple[str, str, bytes | None, str | None, str | None]:
        try:
            res = load_preview(it, folder, DESCRIPTION_EDGE)
            if isinstance(res, PreviewFailure):
                return (it.base_key, it.signature, None, None, None)
            if part == "vector":
                return (it.base_key, it.signature, pack(description_models.image_vector(res.image)), None, None)
            if part == "caption":
                caption, detail = description_models.sentences(res.image)
                return (it.base_key, it.signature, None, caption, detail)
            vector, caption, detail = description_models.describe(res.image)
            return (it.base_key, it.signature, pack(vector), caption, detail)
        except Exception:  # noqa: BLE001 - one bad photo must not fail the batch
            log.debug("description failed for %s", it.base_key, exc_info=True)
            return (it.base_key, it.signature, None, None, None)

    if workers > 1 and len(items) > 1:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(min(workers, len(items)), thread_name_prefix="laica-describe") as ex:
            return list(ex.map(one, items))
    return [one(it) for it in items]


def face_focus_task(item: Item, folder: Path, boxes: list[tuple[float, float, float, float]]
                    ) -> tuple[str, str, list[float]] | None:
    """Focus of each face of one photo, measured on the faces (feature 006, "Subject out of focus")."""
    import numpy as np

    from laica.core.quality import FACE_EDGE, face_focus

    res = load_preview(item, folder, FACE_EDGE)
    if isinstance(res, PreviewFailure):
        return None
    grey = np.asarray(res.image.convert("L"), dtype=np.float32) / 255.0
    return item.base_key, item.signature, face_focus(grey, boxes)


def subject_focus_task(item: Item, folder: Path, box: tuple[float, float, float, float],
                       mask: bytes | None) -> tuple[str, str, float] | None:
    """Focus of the main subject of one photo, measured on the subject (feature 007, rule 6b)."""
    import numpy as np

    from laica.core.quality import FACE_EDGE, subject_focus
    from laica.core.subjects import SubjectInfo, mask_grid

    res = load_preview(item, folder, FACE_EDGE)
    if isinstance(res, PreviewFailure):
        return None
    grey = np.asarray(res.image.convert("L"), dtype=np.float32) / 255.0
    grid = mask_grid(SubjectInfo(clear=True, box=box, mask=mask)) if mask else None
    return item.base_key, item.signature, subject_focus(grey, box, grid)


def sharpness_mask_task(item: Item, folder: Path, edge: int) -> tuple[str, str, int, int, bytes] | None:
    """The sharpness mask of one photo (feature 006 US6, research R12): ``(key, signature, width,
    height, zlib-compressed alpha bytes)`` at the preview size (long edge ≤ ``edge``)."""
    import zlib

    import numpy as np

    from laica.core.quality import sharpness_mask

    res = load_preview(item, folder, edge)
    if isinstance(res, PreviewFailure):
        return None
    grey = np.asarray(res.image.convert("L"), dtype=np.float32) / 255.0
    mask = sharpness_mask(grey)
    h, w = mask.shape
    return item.base_key, item.signature, w, h, zlib.compress(mask.tobytes(), 1)


def _watch_parent() -> None:
    """End this worker when LAICA's main process is gone (a crash or a forced quit would otherwise
    leave idle workers behind; found while packaging, feature 014). Works on every platform:
    the parent's sentinel is signalled when it exits."""
    parent = mp.parent_process()
    if parent is None:
        return

    def wait() -> None:
        parent.join()
        os._exit(0)

    threading.Thread(target=wait, name="laica-parent-watch", daemon=True).start()


def _init_worker() -> None:
    _watch_parent()
    # Background work: the GUI process must win any contention for CPU time.
    if hasattr(os, "nice"):
        with contextlib.suppress(OSError):
            os.nice(5)


def _init_analysis_worker() -> None:
    """The analysis process (faces, quality, subjects): lowest normal priority and one thread per
    library, so previews, thumbnails and the window always win (feature 007 perf)."""
    _watch_parent()
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(var, "1")
    from laica.imaging.accelerator import lower_priority

    lower_priority()
    with contextlib.suppress(Exception):
        import cv2

        cv2.setNumThreads(1)


def _noop() -> None:
    return None


# --------------------------------------------------------------------------------------------
# Pool
# --------------------------------------------------------------------------------------------


def default_processes() -> int:
    """Half the cores: thumbnails stay fast and the GUI and the OS keep cores to themselves."""
    return max(2, (os.cpu_count() or 4) // 2)


class DecodePool:
    """A lazily started spawn-based process pool with an in-thread fallback."""

    def __init__(self, processes: int | None = None, initializer: Callable[[], None] | None = None) -> None:
        self.processes = processes or int(os.environ.get("LAICA_DECODE_PROCESSES", "0")) or default_processes()
        self.initializer = initializer or _init_worker
        self._lock = threading.Lock()
        self._executor: ProcessPoolExecutor | None = None
        self._busy = 0  # jobs submitted and not finished
        self._disabled = os.environ.get("LAICA_NO_PROCESS_POOL") == "1"

    @property
    def active(self) -> bool:
        return not self._disabled

    def _get(self) -> ProcessPoolExecutor | None:
        with self._lock:
            if self._disabled:
                return None
            if self._executor is None:
                try:
                    self._executor = ProcessPoolExecutor(
                        max_workers=self.processes,
                        mp_context=mp.get_context("spawn"),
                        initializer=self.initializer,
                    )
                except (OSError, ValueError, NotImplementedError) as exc:
                    log.warning("Decode process pool unavailable, decoding in threads: %s", exc)
                    self._disabled = True
                    return None
            return self._executor

    def warm(self) -> None:
        """Start the worker processes now, so the first folder load does not wait for them."""
        executor = self._get()
        if executor is None:
            return
        with contextlib.suppress(Exception):
            for _ in range(self.processes):
                executor.submit(_noop)

    def run(self, fn: Callable[..., T], *args: Any) -> T:
        """Run ``fn(*args)`` in a worker process and wait (call from a worker thread only)."""
        executor = self._get()
        if executor is None:
            return fn(*args)
        try:
            future = executor.submit(fn, *args)
        except (BrokenProcessPool, RuntimeError):  # broken, or shut down meanwhile
            return fn(*args)
        with self._lock:
            self._busy += 1
        try:
            return future.result()
        except BrokenProcessPool:
            # A worker process died: keep working in threads from now on.
            log.warning("Decode process pool broke, decoding in threads from now on")
            with self._lock:
                self._disabled = True
            return fn(*args)
        except CancelledError as exc:  # pool shut down while waiting
            raise RuntimeError("decode pool shut down") from exc
        finally:
            with self._lock:
                self._busy -= 1

    @property
    def started(self) -> int:
        """Worker processes running now (a pool starts them only as jobs need them)."""
        with self._lock:
            ex = self._executor
            return len(getattr(ex, "_processes", None) or {}) if ex is not None else 0

    def shrink(self) -> bool:
        """Let go of the worker processes (and the models they hold) when none has a job; the
        next job starts a single process again. True when it did."""
        with self._lock:
            if self._executor is None or self._busy:
                return False
            executor, self._executor = self._executor, None
        executor.shutdown(wait=False, cancel_futures=True)
        return True

    def shutdown(self) -> None:
        with self._lock:
            executor, self._executor = self._executor, None
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)


_shared: DecodePool | None = None
_shared_lock = threading.Lock()


def shared_pool() -> DecodePool:
    """The process-wide pool; shut down at interpreter exit."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = DecodePool()
            atexit.register(_shared.shutdown)
        return _shared


_analysis: DecodePool | None = None


ANALYSIS_PROCESS_BYTES = 1_400_000_000  # one analysis process with faces, subjects (GPU) and quality


def analysis_processes(cpus: int | None = None) -> int:
    """The most analysis processes at once (while the user is idle): a third of the cores, 1–4."""
    return max(1, min(4, (cpus if cpus is not None else (os.cpu_count() or 3)) // 3))


def analysis_pool() -> DecodePool:
    """Low-priority processes for the analyses (faces, quality, subjects and their focus checks);
    the shared pool stays free for previews and thumbnails. Up to ``analysis_processes()``; the
    pool starts them only when several jobs run at once (the user is idle). Shut down at exit."""
    global _analysis
    with _shared_lock:
        if _analysis is None:
            _analysis = DecodePool(processes=analysis_processes(), initializer=_init_analysis_worker)
            atexit.register(_analysis.shutdown)
        return _analysis


_describe: DecodePool | None = None


def describe_pool() -> DecodePool:
    """One low-priority process for the image descriptions (feature 010): their large models are
    loaded once, however many analysis processes run (it uses threads inside when idle)."""
    global _describe
    with _shared_lock:
        if _describe is None:
            _describe = DecodePool(processes=1, initializer=_init_analysis_worker)
            atexit.register(_describe.shutdown)
        return _describe
