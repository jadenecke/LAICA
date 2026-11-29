"""Optional full RAW processing for zoom (FR-010d, research R15).

LibRaw processing can take seconds and is not guaranteed to release the GIL, so it runs in a
dedicated single-worker process. Cancelling terminates that process; the next request starts a
fresh one. Results are kept in memory only (the current item and the last two); nothing is ever
written to disk.
"""

from __future__ import annotations

import multiprocessing as mp
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

CACHE_ITEMS = 3


@dataclass
class DevelopResult:
    key: str
    image: Image.Image | None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.image is not None


def _worker_main(requests: Any, results: Any) -> None:  # pragma: no cover - runs in a subprocess
    import rawpy

    while True:
        job = requests.get()
        if job is None:
            return
        job_id, path = job
        try:
            with rawpy.imread(path) as raw:
                rgb = raw.postprocess(
                    use_camera_wb=True,
                    output_bps=8,
                    no_auto_bright=True,
                    demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
                )
            h, w = int(rgb.shape[0]), int(rgb.shape[1])
            results.put((job_id, w, h, rgb.tobytes(), None))
        except Exception as exc:  # noqa: BLE001
            results.put((job_id, 0, 0, b"", f"{type(exc).__name__}: {exc}"))


class RawDeveloper:
    def __init__(self) -> None:
        self._ctx = mp.get_context("spawn")
        self._lock = threading.Lock()
        self._proc: Any = None
        self._requests: Any = None
        self._results: Any = None
        self._listener: threading.Thread | None = None
        self._job_id = 0
        self._pending: tuple[int, str, Callable[[DevelopResult], None]] | None = None
        self.cache: OrderedDict[str, Image.Image] = OrderedDict()

    # -- worker lifecycle ----------------------------------------------------------------

    def _ensure_worker(self) -> None:
        if self._proc is not None and self._proc.is_alive():
            return
        self._requests = self._ctx.Queue()
        self._results = self._ctx.Queue()
        self._proc = self._ctx.Process(
            target=_worker_main, args=(self._requests, self._results), daemon=True,
            name="laica-raw-develop",
        )
        self._proc.start()
        results = self._results
        self._listener = threading.Thread(target=self._listen, args=(results,), daemon=True)
        self._listener.start()

    def _stop_worker(self) -> None:
        proc, results = self._proc, self._results
        self._proc = self._requests = self._results = None
        if proc is not None and proc.is_alive():
            proc.terminate()
            proc.join(timeout=5)
        if results is not None:
            results.put(None)  # stop the listener

    def _listen(self, results: Any) -> None:
        while True:
            try:
                msg = results.get()
            except (EOFError, OSError):
                return
            if msg is None:
                return
            job_id, w, h, data, error = msg
            with self._lock:
                pending = self._pending
                if pending is None or pending[0] != job_id:
                    continue  # stale result of a cancelled job
                self._pending = None
            _, key, callback = pending
            if error is None:
                img = Image.frombytes("RGB", (w, h), data)
                with self._lock:
                    self.cache[key] = img
                    self.cache.move_to_end(key)
                    while len(self.cache) > CACHE_ITEMS:
                        self.cache.popitem(last=False)
                callback(DevelopResult(key, img))
            else:
                callback(DevelopResult(key, None, error))

    # -- public API ----------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._pending is not None

    def cached(self, key: str) -> Image.Image | None:
        with self._lock:
            return self.cache.get(key)

    def request(self, key: str, path: Path, on_done: Callable[[DevelopResult], None]) -> None:
        """Process ``path``; a new request cancels any job still running."""
        cached = self.cached(key)
        if cached is not None:
            on_done(DevelopResult(key, cached))
            return
        if self.busy:
            self.cancel()
        with self._lock:
            self._job_id += 1
            job_id = self._job_id
            self._pending = (job_id, key, on_done)
        self._ensure_worker()
        self._requests.put((job_id, str(path)))

    def cancel(self) -> None:
        with self._lock:
            running = self._pending is not None
            self._pending = None
        if running:
            self._stop_worker()

    def shutdown(self) -> None:
        with self._lock:
            self._pending = None
        if self._requests is not None and self._proc is not None and self._proc.is_alive():
            try:
                self._requests.put(None)
                self._proc.join(timeout=2)
            except (OSError, ValueError):
                pass
        self._stop_worker()
