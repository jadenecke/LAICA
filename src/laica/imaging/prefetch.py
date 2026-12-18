"""Prioritised, cancellable background work (research R6).

Large-view decoding runs on these threads (it releases the GIL); gallery thumbnails and metadata
are handed on to the process pool in ``decode_pool``, so the threads only wait. Jobs are kept in
a priority order: the large view's current item first, then its neighbours, visible thumbnails,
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
    ANALYSIS = 6  # similarity descriptors for grouping (feature 003): after every thumbnail


@dataclass(order=True)
class _Job:
    priority: int
    seq: int
    key: Hashable = field(compare=False)
    fn: Callable[[], Any] = field(compare=False)
    cancelled: bool = field(default=False, compare=False)


def tagged[T](gen: int, fn: Callable[..., T], *args: Any) -> Callable[[], tuple[int, T]]:
    """A job that runs ``fn(*args)`` and returns ``(gen, result)`` — the folder generation travels
    with the result, so late results of an earlier folder are ignored."""
    return lambda: (gen, fn(*args))


def default_workers() -> int:
    return max(2, (os.cpu_count() or 2) - 1)


class JobScheduler:
    """A priority queue served by worker threads. One pending job per key.

    Jobs live in *lanes*: one per concurrency-limited kind, one for background work and one for
    everything else. Each lane is a heap, so choosing the next job only compares the lane heads
    (cheap even with thousands of queued thumbnails), and idle workers sleep until a job is
    submitted or one finishes; they never poll.
    """

    _MAIN = "main"
    _BACKGROUND = "background"

    def __init__(
        self,
        on_result: Callable[[Hashable, Any], None],
        workers: int | None = None,
        limits: dict[str, int] | None = None,
        background: tuple[int, int] | None = None,
        groups: dict[str, str] | None = None,
        yield_to: tuple[int, int] | None = None,
    ) -> None:
        """``limits`` caps concurrently running jobs per kind (the first element of a tuple key).
        ``groups`` maps kinds to a shared lane name: kinds of one group share its limit (e.g. all
        model analyses together run one at a time).
        ``yield_to`` is ``(urgent_max, held_min)``: while a job of priority ≤ ``urgent_max`` is
        queued or running (the large view waiting for its photo), no new job of priority
        ≥ ``held_min`` starts; running ones finish.

        ``background`` is ``(min_priority, max_running)``: low-priority work never uses every
        worker, so a newly visible thumbnail or the large view always finds a free one.
        """
        self._on_result = on_result
        self._caps: dict[str, int] = {f"kind:{k}": v for k, v in (limits or {}).items()}
        self._background = background
        self._groups = dict(groups or {})
        self._yield_to = yield_to
        self._running_prio: dict[Hashable, int] = {}
        self._urgent_pending: set[Hashable] = set()  # queued keys at an urgent priority (yield_to)
        self._urgent_running = 0
        if background is not None:
            self._caps[self._BACKGROUND] = background[1]
        self._lanes: dict[str, list[_Job]] = {}
        self._lane_running: dict[str, int] = {}
        self._pending: dict[Hashable, _Job] = {}
        self._running: set[Hashable] = set()
        self._cv = threading.Condition()
        self._seq = itertools.count()
        self._stopped = False
        self._threads = [
            threading.Thread(target=self._worker, name=f"laica-worker-{i}", daemon=True)
            for i in range(workers or default_workers())
        ]
        for t in self._threads:
            t.start()

    def set_background_limit(self, n: int) -> None:
        """How many low-priority jobs may run at once (more while the user is idle); running jobs
        are not stopped, new ones start as the limit allows."""
        with self._cv:
            if self._background is None:
                return
            self._caps[self._BACKGROUND] = max(1, n)
            self._cv.notify_all()

    def set_limit(self, kind: str, n: int) -> None:
        """How many jobs of ``kind`` (or of its group) may run at once; see ``set_background_limit``."""
        with self._cv:
            name = f"kind:{self._groups.get(kind, kind)}"
            if name in self._caps:
                self._caps[name] = max(1, n)
                self._cv.notify_all()

    def set_group(self, kind: str, group: str, limit: int) -> None:
        """Put ``kind`` into the lane ``group`` (capped at ``limit``), queued jobs included; jobs
        already running finish where they are."""
        with self._cv:
            if self._groups.get(kind, kind) == group:
                self._caps[f"kind:{group}"] = max(1, limit)
                return
            self._groups[kind] = group
            self._caps[f"kind:{group}"] = max(1, limit)
            moved: list[_Job] = []
            for heap in self._lanes.values():
                keep = [j for j in heap if self._kind(j.key) != kind]
                moved.extend(j for j in heap if self._kind(j.key) == kind)
                if len(keep) != len(heap):
                    heap[:] = keep
                    heapq.heapify(heap)
            for job in moved:
                heapq.heappush(self._lanes.setdefault(self._lane(job.key, job.priority), []), job)
            self._cv.notify_all()

    def limit(self, kind: str) -> int:
        with self._cv:
            return self._caps.get(f"kind:{self._groups.get(kind, kind)}", 0)

    @property
    def background_limit(self) -> int:
        with self._cv:
            return self._caps.get(self._BACKGROUND, 0)

    # -- submission ----------------------------------------------------------------------

    def _lane(self, key: Hashable, priority: int) -> str:
        name = self._kind(key)
        kind = f"kind:{self._groups.get(name, name)}"
        if kind in self._caps:
            return kind
        if self._background is not None and priority >= self._background[0]:
            return self._BACKGROUND
        return self._MAIN

    def _push(self, job: _Job) -> None:
        """Queue ``job`` (lock held)."""
        self._pending[job.key] = job
        self._track(job.key, job.priority)
        heapq.heappush(self._lanes.setdefault(self._lane(job.key, job.priority), []), job)
        self._cv.notify()

    def submit(self, key: Hashable, priority: int, fn: Callable[[], Any], skip_running: bool = False) -> None:
        """Queue ``fn`` under ``key``; an equal key already queued at the same or a better priority
        wins. ``skip_running``: also do nothing while the key runs (its result is on the way)."""
        with self._cv:
            if self._stopped or (skip_running and key in self._running):
                return
            existing = self._pending.get(key)
            if existing is not None:
                if existing.priority <= priority:
                    return
                existing.cancelled = True
            self._push(_Job(int(priority), next(self._seq), key, fn))

    def reprioritise(self, key: Hashable, priority: int) -> None:
        with self._cv:
            job = self._pending.get(key)
            if job is None or job.priority == priority:
                return
            job.cancelled = True
            self._push(_Job(int(priority), next(self._seq), key, job.fn))

    def cancel(self, key: Hashable) -> None:
        with self._cv:
            job = self._pending.pop(key, None)
            self._urgent_pending.discard(key)
            if job is not None:
                job.cancelled = True
                self._cv.notify_all()  # held work may start now

    def cancel_where(self, predicate: Callable[[Hashable], bool]) -> None:
        with self._cv:
            for key in [k for k in self._pending if predicate(k)]:
                self._pending.pop(key).cancelled = True
                self._urgent_pending.discard(key)
            self._cv.notify_all()  # held work may start now

    def clear(self) -> None:
        self.cancel_where(lambda _k: True)

    def shutdown(self) -> None:
        with self._cv:
            self._stopped = True
            for job in self._pending.values():
                job.cancelled = True
            self._pending.clear()
            self._lanes.clear()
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

    def _is_urgent(self, priority: int) -> bool:
        return self._yield_to is not None and priority <= self._yield_to[0]

    def _track(self, key: Hashable, priority: int) -> None:
        """Keep the set of queued urgent keys in step with ``_pending`` (lock held)."""
        if self._is_urgent(priority):
            self._urgent_pending.add(key)
        else:
            self._urgent_pending.discard(key)

    def _urgent_waiting(self) -> bool:
        """A large-view job is queued or running (constant time: the scheduler holds thousands of
        queued thumbnails while a folder loads)."""
        return bool(self._urgent_pending) or self._urgent_running > 0

    def _pop_allowed(self) -> tuple[_Job, str] | None:
        """Pop the best job from a lane that is under its cap (lock held)."""
        best: _Job | None = None
        best_lane = ""
        hold = self._yield_to is not None and self._urgent_waiting()
        for lane, heap in self._lanes.items():
            while heap and (heap[0].cancelled or self._pending.get(heap[0].key) is not heap[0]):
                heapq.heappop(heap)  # cancelled or superseded
            if not heap:
                continue
            cap = self._caps.get(lane)
            if cap is not None and self._lane_running.get(lane, 0) >= cap:
                continue
            if hold and self._yield_to is not None and heap[0].priority >= self._yield_to[1]:
                continue  # the large view waits for its photo: background work waits too
            if best is None or heap[0] < best:
                best, best_lane = heap[0], lane
        if best is None:
            return None
        heapq.heappop(self._lanes[best_lane])
        return best, best_lane

    def _worker(self) -> None:
        while True:
            with self._cv:
                picked = None
                while not self._stopped and (picked := self._pop_allowed()) is None:
                    self._cv.wait()
                if self._stopped or picked is None:
                    return
                job, lane = picked
                del self._pending[job.key]
                self._urgent_pending.discard(job.key)
                self._running.add(job.key)
                self._running_prio[job.key] = job.priority
                urgent = self._is_urgent(job.priority)  # counted per job: a key can run twice at once
                if urgent:
                    self._urgent_running += 1
                self._lane_running[lane] = self._lane_running.get(lane, 0) + 1
            try:
                result: Any = job.fn()
            except Exception as exc:  # noqa: BLE001 - delivered to the callback
                result = exc
            with self._cv:
                self._running.discard(job.key)
                self._running_prio.pop(job.key, None)
                if urgent:
                    self._urgent_running -= 1
                self._lane_running[lane] -= 1
                self._cv.notify_all()  # a cap freed up; wait_idle may be waiting too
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
        # A full-size image already decoding is not decoded again (its result is on the way).
        self.jobs.submit(("preview", item_key, max_edge), priority, lambda: self._loader(item_key, max_edge),
                         skip_running=max_edge is None)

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
