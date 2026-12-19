"""Feature 017 (US7, SC-007): Keep / Reject / stars stay instant in large folders.

Synthetic flat photos are all "suggested to remove", the worst case for the section rebuild
(quadratic before the fix in 267f83b). Runs offscreen; opt-in (``-m perf``).
"""

from __future__ import annotations

import statistics
import threading
import time
from pathlib import Path

import pytest

from laica.core.models import Mark
from laica.ui.main_window import MainWindow
from tests.helpers.trees import Shot, make_tree
from tests.ui.conftest import open_and_wait, window  # noqa: F401 - fixture

pytestmark = pytest.mark.perf


def _decide(qtbot, w: MainWindow, n: int) -> list[float]:  # noqa: ANN001
    w.gallery.list.setFocus()
    w.gallery.list.select_row(10)
    times = []
    for i in range(n):
        t = time.perf_counter()
        if i % 2:
            w.set_mark(Mark.KEEP)
        else:
            w.set_rating(i % 5)
        times.append((time.perf_counter() - t) * 1000)
        qtbot.wait(10)
    return times


@pytest.mark.parametrize(("photos", "budget_ms"), [(1000, 100.0), (8000, 400.0)])
def test_decision_latency(qtbot, window: MainWindow, tmp_path: Path, photos: int, budget_ms: float) -> None:  # noqa: ANN001, F811
    folder = make_tree(tmp_path / "shoot", [Shot(f"D{i // 400}/IMG_{i:05d}") for i in range(photos)])
    window.store.set_setting("rejects.level", "normal")
    window.store.set_setting("rejects.off", "")
    open_and_wait(qtbot, window, folder, timeout=600000)
    qtbot.waitUntil(lambda: window.metadata_settled, timeout=600000)
    qtbot.waitUntil(lambda: len(window.rejects.order) >= photos * 0.9, timeout=900000)
    writers: list[str] = []
    write = window.store.write_decisions

    def spy(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        writers.append(threading.current_thread().name)
        return write(*args, **kwargs)

    window.store.write_decisions = spy  # type: ignore[method-assign]
    times = _decide(qtbot, window, 20)
    median = statistics.median(times)
    print(f"{photos} photos, {len(window.rejects.order)} suggested: median {median:.0f} ms, max {max(times):.0f} ms")
    assert median <= budget_ms
    qtbot.waitUntil(lambda: len(writers) >= 20, timeout=10000)
    assert threading.main_thread().name not in writers  # the window never waits for the disk
