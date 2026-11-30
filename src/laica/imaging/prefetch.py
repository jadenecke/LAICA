"""Prioritised, cancellable background work (research R6).

Decoding releases the GIL, so a pool of plain threads gives real parallelism. Jobs are kept in a
priority heap: the large view's current item first, then its neighbours, visible thumbnails,
metadata and finally off-screen thumbnails. Results are delivered through a callback; the UI
wraps it in a queued Qt signal.
"""

from __future__ import annotations

import contextlib
import heapq
import itertools
import os
import threading
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

PREVIEW_EDGE_SCREEN = 2560  # long edge for fit-to-window previews


class Priority(IntEnum):
    VIEWER_CURRENT = 0
    VIEWER_NEIGHBOUR = 1
    VISIBLE = 2
    METADATA = 3  # before off-screen thumbnails: the capture-time re-order waits for it
    OFFSCREEN = 4
    BACKGROUND = 5


@dataclass(order=True)
class _Job:
    priority: int
    seq: int
    key: Hashable = field(compare=False)
    fn: Callable[[], Any] = field(compare=False)
    cancelled: bool = field(default=False, compare=False)


def default_workers() -> int:
    return max(2, (os.cpu_count() or 2) - 1)


class JobScheduler:
    """A priority queue served by worker threads. One pending job per key."""

    def __init__(
        self,
        on_result: Callable[[Hashable, Any], None],
        workers: int | None = None,
        limits: dict[str, int] | None = None,
        background: tuple[int, int] | None = None,
    ) -> None:
        """``limits`` caps concurrently running jobs per kind (the first element of a tuple key).

        Pure-Python work such as EXIF parsing holds the GIL; capping it keeps the GUI thread
        responsive (research R6).
        """
        self._on_result = on_result
        self._limits = limits or {}
        self._running_kinds: dict[str, int] = {}
        # (min_priority, max_running): low-priority background work never uses every worker.
        self._background = background
        self._running_background = 0
        self._heap: list[_Job] = []
        self._pending: dict[Hashable, _Job] = {}
        self._running: set[Hashable] = set()
        self._cv = threading.Condition()
        self._seq = itertools.count()
        self._stopped = False
        self._idle_callbacks: list[Callable[[], None]] = []
        self._threads = [
            threading.Thread(target=self._worker, name=f"laica-worker-{i}", daemon=True)
            for i in range(workers or default_workers())
        ]
        for t in self._threads:
            t.start()

    # -- submission ----------------------------------------------------------------------

    def submit(self, key: Hashable, priority: int, fn: Callable[[], Any]) -> None:
        with self._cv:
            if self._stopped:
                return
            existing = self._pending.get(key)
            if existing is not None:
                if existing.priority <= priority:
                    return
                existing.cancelled = True
            job = _Job(int(priority), next(self._seq), key, fn)
            self._pending[key] = job
            heapq.heappush(self._heap, job)
            self._cv.notify()

    def reprioritise(self, key: Hashable, priority: int) -> None:
        with self._cv:
            job = self._pending.get(key)
            if job is None or job.priority == priority:
                return
            job.cancelled = True
            new = _Job(int(priority), next(self._seq), key, job.fn)
            self._pending[key] = new
            heapq.heappush(self._heap, new)
            self._cv.notify()

    def cancel(self, key: Hashable) -> None:
        with self._cv:
            job = self._pending.pop(key, None)
            if job is not None:
                job.cancelled = True

    def cancel_where(self, predicate: Callable[[Hashable], bool]) -> None:
        with self._cv:
            for key in [k for k in self._pending if predicate(k)]:
                self._pending.pop(key).cancelled = True

    def pending_keys(self) -> list[Hashable]:
        with self._cv:
            return list(self._pending)

    def is_pending(self, key: Hashable) -> bool:
        with self._cv:
            return key in self._pending or key in self._running

    def clear(self) -> None:
        self.cancel_where(lambda _k: True)

    def shutdown(self) -> None:
        with self._cv:
            self._stopped = True
            for job in self._pending.values():
                job.cancelled = True
            self._pending.clear()
            self._cv.notify_all()

    def wait_idle(self, timeout: float = 10.0) -> bool:
        """Block until no job is pending or running (tests and benchmarks)."""
        import time

        deadline = time.monotonic() + timeout
        with self._cv:
            while self._pending or self._running:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cv.wait(remaining)
        return True

    # -- worker --------------------------------------------------------------------------

    @staticmethod
    def _kind(key: Hashable) -> str:
        return str(key[0]) if isinstance(key, tuple) and key else ""

    def _is_background(self, job: _Job) -> bool:
        return self._background is not None and job.priority >= self._background[0]

    def _pop_allowed(self) -> _Job | None:
        """Pop the best job whose kind is under its concurrency limit (lock held)."""
        skipped: list[_Job] = []
        found: _Job | None = None
        while self._heap:
            job = heapq.heappop(self._heap)
            if job.cancelled:
                continue
            limit = self._limits.get(self._kind(job.key))
            if limit is not None and self._running_kinds.get(self._kind(job.key), 0) >= limit:
                skipped.append(job)
                continue
            if (self._background is not None and self._is_background(job)
                    and self._running_background >= self._background[1]):
                skipped.append(job)
                continue
            found = job
            break
        for job in skipped:
            heapq.heappush(self._heap, job)
        return found

    def _worker(self) -> None:
        while True:
            with self._cv:
                while not self._stopped and not self._heap:
                    self._cv.wait()
                if self._stopped:
                    return
                job = self._pop_allowed()
                if job is None:
                    self._cv.wait(0.05)
                    continue
                if job.cancelled or self._pending.get(job.key) is not job:
                    continue
                del self._pending[job.key]
                self._running.add(job.key)
                kind = self._kind(job.key)
                self._running_kinds[kind] = self._running_kinds.get(kind, 0) + 1
                is_background = self._is_background(job)
                if is_background:
                    self._running_background += 1
            try:
                result: Any = job.fn()
            except Exception as exc:  # noqa: BLE001 - delivered to the callback
                result = exc
            with self._cv:
                self._running.discard(job.key)
                kind = self._kind(job.key)
                self._running_kinds[kind] = self._running_kinds.get(kind, 1) - 1
                if is_background:
                    self._running_background -= 1
                self._cv.notify_all()
            if not self._stopped:
                with contextlib.suppress(Exception):  # never kill a worker
                    self._on_result(job.key, result)


class PreviewScheduler:
    """Preview requests keyed by (item_key, max_edge) on top of a shared ``JobScheduler``."""

    def __init__(
        self,
        jobs: JobScheduler,
        loader: Callable[[str, int | None], Any],
    ) -> None:
        self.jobs = jobs
        self._loader = loader
        self._visible: set[str] = set()
        self.viewer_key: str | None = None
        self.viewer_zoomed = False

    def request(self, item_key: str, max_edge: int | None, priority: int) -> None:
        self.jobs.submit(("preview", item_key, max_edge), priority, lambda: self._loader(item_key, max_edge))

    def cancel(self, item_key: str) -> None:
        self.jobs.cancel_where(lambda k: isinstance(k, tuple) and k[0] == "preview" and k[1] == item_key)

    def set_visible(self, keys: Iterable[str], max_edge: int) -> None:
        """Visible thumbnails first; pending thumbnails that scrolled away are demoted."""
        new_visible = set(keys)
        for key in self._visible - new_visible:
            self.jobs.reprioritise(("preview", key, max_edge), Priority.OFFSCREEN)
        for key in new_visible:
            self.jobs.reprioritise(("preview", key, max_edge), Priority.VISIBLE)
        self._visible = new_visible

    def set_viewer(self, current_key: str | None, zoomed: bool) -> None:
        """Large-view prefetch (implemented by the large view in US3)."""
        self.viewer_key = current_key
        self.viewer_zoomed = zoomed
