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


def test_grouped_kinds_share_one_limit() -> None:
    """Feature 007 perf: all model analyses share one lane and run one at a time."""
    running = 0
    peak = 0
    order: list[str] = []
    lock = threading.Lock()

    def job(kind: str) -> None:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
            order.append(kind)
        time.sleep(0.01)
        with lock:
            running -= 1

    groups = {"face": "analysis", "quality": "analysis", "subjects": "analysis", "subject_focus": "analysis"}
    jobs = JobScheduler(lambda _k, _r: None, workers=6, limits={"analysis": 1}, groups=groups)
    for i in range(8):
        for kind in ("face", "quality", "subjects"):
            jobs.submit((kind, i), Priority.ANALYSIS, lambda kind=kind: job(kind))
    jobs.submit(("subject_focus", 0), Priority.BACKGROUND, lambda: job("subject_focus"))
    assert jobs.wait_idle(10)
    jobs.shutdown()
    assert peak == 1
    assert order.index("subject_focus") <= 2  # a focus check jumps the queued analyses


def test_running_full_preview_is_not_started_twice() -> None:
    release = threading.Event()
    runs: list[int] = []

    def slow() -> None:
        runs.append(1)
        release.wait(5)

    jobs = JobScheduler(lambda _k, _r: None, workers=3)
    jobs.submit(("preview", "a", None), Priority.VIEWER_CURRENT, slow, skip_running=True)
    time.sleep(0.05)
    jobs.submit(("preview", "a", None), Priority.VIEWER_CURRENT, slow, skip_running=True)  # still running
    time.sleep(0.05)
    release.set()
    assert jobs.wait_idle(5)
    jobs.shutdown()
    assert len(runs) == 1


def test_background_waits_while_the_large_view_waits() -> None:
    order: list[str] = []
    release = threading.Event()

    def viewer() -> None:
        release.wait(5)
        order.append("viewer")

    jobs = JobScheduler(lambda _k, _r: None, workers=4,
                        yield_to=(Priority.VIEWER_NEIGHBOUR, Priority.OFFSCREEN))
    jobs.submit(("preview", "cur", None), Priority.VIEWER_CURRENT, viewer)
    time.sleep(0.05)
    for i in range(3):
        jobs.submit(("desc", i), Priority.ANALYSIS, lambda i=i: order.append(f"desc{i}"))
    jobs.submit(("preview", "vis", 512), Priority.VISIBLE, lambda: order.append("visible"))
    time.sleep(0.1)
    assert order == ["visible"]  # visible thumbnails are not held, analysis is
    release.set()
    assert jobs.wait_idle(5)
    jobs.shutdown()
    assert order[1] == "viewer" and sorted(order[2:]) == ["desc0", "desc1", "desc2"]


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


def test_same_urgent_key_running_twice_releases_the_hold() -> None:
    """Feature 008: a large-view job re-submitted while it runs must not hold background work forever."""
    release = threading.Event()
    done: list[str] = []
    jobs = JobScheduler(lambda _k, _r: None, workers=4,
                        yield_to=(Priority.VIEWER_NEIGHBOUR, Priority.OFFSCREEN))
    jobs.submit(("preview", "a", 2048), Priority.VIEWER_CURRENT, release.wait)
    time.sleep(0.05)
    jobs.submit(("preview", "a", 2048), Priority.VIEWER_CURRENT, release.wait)  # same key, runs too
    time.sleep(0.05)
    release.set()
    assert jobs.wait_idle(5)
    jobs.submit(("desc", 1), Priority.ANALYSIS, lambda: done.append("desc"))
    assert jobs.wait_idle(5) and done == ["desc"]
    jobs.shutdown()
