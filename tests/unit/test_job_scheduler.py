"""JobScheduler (research R6): priorities, per-kind and background caps, cancellation."""

from __future__ import annotations

import threading
import time
from collections.abc import Hashable
from typing import Any

from laica.imaging.prefetch import JobScheduler, Priority


class _Recorder:
    def __init__(self) -> None:
        self.results: list[tuple[Hashable, Any]] = []
        self.lock = threading.Lock()

    def __call__(self, key: Hashable, result: Any) -> None:
        with self.lock:
            self.results.append((key, result))


def test_runs_in_priority_order() -> None:
    rec = _Recorder()
    gate = threading.Event()
    jobs = JobScheduler(rec, workers=1)
    jobs.submit(("block",), 0, gate.wait)  # occupies the only worker
    time.sleep(0.05)
    jobs.submit(("p", "low"), Priority.OFFSCREEN, lambda: "low")
    jobs.submit(("p", "high"), Priority.VIEWER_CURRENT, lambda: "high")
    jobs.submit(("p", "mid"), Priority.VISIBLE, lambda: "mid")
    gate.set()
    assert jobs.wait_idle(5)
    assert [r for _, r in rec.results[1:]] == ["high", "mid", "low"]
    jobs.shutdown()


def test_reprioritise_and_cancel() -> None:
    rec = _Recorder()
    gate = threading.Event()
    jobs = JobScheduler(rec, workers=1)
    jobs.submit(("block",), 0, gate.wait)
    time.sleep(0.05)
    jobs.submit(("p", "a"), Priority.OFFSCREEN, lambda: "a")
    jobs.submit(("p", "b"), Priority.OFFSCREEN, lambda: "b")
    jobs.submit(("p", "c"), Priority.OFFSCREEN, lambda: "c")
    jobs.reprioritise(("p", "c"), Priority.VISIBLE)
    jobs.cancel(("p", "a"))
    gate.set()
    assert jobs.wait_idle(5)
    assert [r for _, r in rec.results[1:]] == ["c", "b"]
    jobs.shutdown()


def _peak(limits: dict[str, int] | None, background: tuple[int, int] | None, kind: str,
          priority: int) -> int:
    running = 0
    peak = 0
    lock = threading.Lock()

    def job() -> None:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.02)
        with lock:
            running -= 1

    jobs = JobScheduler(lambda _k, _r: None, workers=6, limits=limits, background=background)
    for i in range(30):
        jobs.submit((kind, i), priority, job)
    assert jobs.wait_idle(10)
    jobs.shutdown()
    return peak


def test_kind_limit_caps_concurrency() -> None:
    assert _peak({"meta": 2}, None, "meta", Priority.METADATA) == 2


def test_background_cap_leaves_workers_free() -> None:
    assert _peak(None, (Priority.OFFSCREEN, 2), "preview", Priority.OFFSCREEN) == 2
    assert _peak(None, (Priority.OFFSCREEN, 2), "preview", Priority.VISIBLE) > 2


def test_urgent_job_runs_while_background_is_capped() -> None:
    rec = _Recorder()
    release = threading.Event()
    jobs = JobScheduler(rec, workers=3, background=(Priority.OFFSCREEN, 2))
    for i in range(20):
        jobs.submit(("bg", i), Priority.OFFSCREEN, release.wait)
    time.sleep(0.05)
    done = threading.Event()
    jobs.submit(("urgent",), Priority.VIEWER_CURRENT, done.set)
    assert done.wait(2), "the free worker should take the urgent job at once"
    release.set()
    assert jobs.wait_idle(5)
    jobs.shutdown()


def test_exceptions_are_delivered() -> None:
    rec = _Recorder()
    jobs = JobScheduler(rec, workers=1)

    def boom() -> None:
        raise ValueError("bad file")

    jobs.submit(("x",), 0, boom)
    assert jobs.wait_idle(5)
    assert isinstance(rec.results[0][1], ValueError)
    jobs.shutdown()
