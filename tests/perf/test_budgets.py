"""Performance budgets (T081): quickstart P1–P7, SC-001–SC-003, SC-002a.

Run with ``pytest tests/perf -m perf`` on a CPU-only reference machine.
"""

from __future__ import annotations

import statistics
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.models import Item, Mark
from laica.core.session_store import SessionStore
from laica.ui import gc_guard
from laica.ui.loupe_view import QUALITY_FULL, QUALITY_SCREEN
from laica.ui.main_window import LOUPE_PAGE, MainWindow
from laica.ui.shortcuts import ActionRegistry
from laica.ui.theme import warm_fonts
from tests.perf.watchdog import EventLoopWatchdog
from tests.ui.conftest import send_key

pytestmark = pytest.mark.perf

RESULTS: dict[str, str] = {}


def _p95(samples: list[float]) -> float:
    return statistics.quantiles(samples, n=20)[-1] if len(samples) >= 20 else max(samples)


def _wait_until(pred: Callable[[], bool], timeout: float = 30.0) -> float:
    start = time.perf_counter()
    while not pred():
        QApplication.processEvents()
        if time.perf_counter() - start > timeout:
            raise TimeoutError
        time.sleep(0.001)
    return (time.perf_counter() - start) * 1000


@pytest.fixture
def perf_window(qtbot, tmp_path: Path) -> Iterator[MainWindow]:  # noqa: ANN001
    app = QApplication.instance()
    import sys

    sys.setswitchinterval(0.001)  # as in laica.app.create_app
    store = SessionStore(tmp_path / "s.sqlite3")
    registry = ActionRegistry()
    w = MainWindow(store, registry)
    gc_guard.install(app)  # type: ignore[arg-type]  # as in laica.app.create_app
    qtbot.addWidget(w)
    w.resize(1440, 900)
    w.show()
    qtbot.waitExposed(w)
    warm_fonts(app)  # as in laica.app.create_app  # type: ignore[arg-type]
    yield w
    w.shutdown()
    store.close()


def _key(qtbot, w: MainWindow, key: Qt.Key) -> None:  # noqa: ANN001
    send_key(qtbot, w, key)


def test_p1_p4_open_folder_first_thumbnails(perf_window: MainWindow, big_folder: Path) -> None:
    w = perf_window
    dog = EventLoopWatchdog()
    dog.start()
    t0 = time.perf_counter()
    w.open_folder(big_folder)
    _wait_until(lambda: w.session is not None and w.model.rowCount() > 0)

    def first_screen_ready() -> bool:
        keys = w.gallery.list.visible_keys()
        return bool(keys) and all(k in w.model.thumbs for k in keys)

    _wait_until(first_screen_ready)
    elapsed = time.perf_counter() - t0
    _wait_until(lambda: w.metadata_settled, timeout=120)
    stall = dog.stop()
    RESULTS["P1 first thumbnails"] = f"{elapsed:.2f} s"
    RESULTS["P4 longest stall (load)"] = f"{stall:.0f} ms"
    assert elapsed <= 3.0, f"first thumbnails after {elapsed:.2f}s"
    assert stall <= 50, f"GUI thread stalled {stall:.0f} ms"


def _open_loupe_warm(qtbot, w: MainWindow, folder: Path) -> None:  # noqa: ANN001
    if w.session is None:
        w.open_folder(folder)
        _wait_until(lambda: w.session is not None and w.model.rowCount() > 0)
        _wait_until(lambda: w.metadata_settled, timeout=120)
    w.gallery.list.setFocus()
    w.gallery.list.select_row(0)
    _key(qtbot, w, Qt.Key.Key_Return)
    assert w.stack.currentIndex() == LOUPE_PAGE


def _next_timings(qtbot, w: MainWindow, quality: int, n: int = 20) -> list[float]:  # noqa: ANN001
    samples = []
    for _ in range(n):
        w.jobs.wait_idle(30)  # prefetch warm
        QApplication.processEvents()
        t0 = time.perf_counter()
        _key(qtbot, w, Qt.Key.Key_Right)
        _wait_until(lambda: w.loupe.quality >= quality)
        w.loupe.repaint()
        samples.append((time.perf_counter() - t0) * 1000)
    return samples


def test_p2_next_item_in_large_view(qtbot, perf_window: MainWindow, big_folder: Path) -> None:  # noqa: ANN001
    w = perf_window
    _open_loupe_warm(qtbot, w, big_folder)
    p95 = _p95(_next_timings(qtbot, w, QUALITY_SCREEN))
    RESULTS["P2 next item (fit) p95"] = f"{p95:.0f} ms"
    assert p95 <= 100


def test_p5_p6_zoom_change_and_next_at_100(qtbot, perf_window: MainWindow, big_folder: Path) -> None:  # noqa: ANN001
    w = perf_window
    _open_loupe_warm(qtbot, w, big_folder)
    _wait_until(lambda: w.loupe.quality >= QUALITY_SCREEN)
    zoom_samples = []
    for _ in range(20):
        t0 = time.perf_counter()
        w.zoom_toggle()
        w.loupe.repaint()
        zoom_samples.append((time.perf_counter() - t0) * 1000)
    if not w.loupe.zoomed:
        w.zoom_toggle()
    p95_zoom = _p95(zoom_samples)
    p95_next = _p95(_next_timings(qtbot, w, QUALITY_FULL))
    RESULTS["P5 zoom change p95"] = f"{p95_zoom:.0f} ms"
    RESULTS["P6 next item at 100% p95"] = f"{p95_next:.0f} ms"
    assert p95_zoom <= 100
    assert p95_next <= 100


def test_zoom_wheel_updates(qtbot, perf_window: MainWindow, big_folder: Path) -> None:  # noqa: ANN001
    """Feature 002 SC-003: wheel zoom on a 24 MP photo, ≤ 100 ms per update, anchor drift ≤ 2 px."""
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent

    w = perf_window
    _open_loupe_warm(qtbot, w, big_folder)
    _wait_until(lambda: w.loupe.quality >= QUALITY_SCREEN)
    lv = w.loupe
    pos = QPointF(lv.width() * 0.4, lv.height() * 0.45)
    r = lv.image_rect()
    rel = ((pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height())
    samples, drift = [], 0.0
    for i in range(30):
        notches = 1 if i < 15 else -1
        ev = QWheelEvent(pos, lv.mapToGlobal(pos), QPoint(), QPoint(0, 120 * notches),
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                         Qt.ScrollPhase.NoScrollPhase, False)
        t0 = time.perf_counter()
        QApplication.sendEvent(lv, ev)
        lv.repaint()
        samples.append((time.perf_counter() - t0) * 1000)
        if lv.state.scale is not None:
            r = lv.image_rect()
            px, py = r.x() + rel[0] * r.width(), r.y() + rel[1] * r.height()
            drift = max(drift, abs(px - pos.x()), abs(py - pos.y()))
    p95 = _p95(samples)
    RESULTS["Wheel zoom update p95 (002 SC-003)"] = f"{p95:.0f} ms, drift {drift:.1f} px"
    assert p95 <= 100
    assert drift <= 2


def test_p3_keypress_to_visible_mark(qtbot, perf_window: MainWindow, big_folder: Path) -> None:  # noqa: ANN001
    w = perf_window
    w.open_folder(big_folder)
    _wait_until(lambda: w.session is not None and w.model.rowCount() > 0)
    w.store.set_setting("auto_advance", "false")
    w.gallery.list.setFocus()
    samples = []
    for i in range(40):
        w.gallery.list.select_row(i)
        key = w.gallery.list.current_key()
        assert key is not None
        item = w.model.item(key)
        assert isinstance(item, Item)
        t0 = time.perf_counter()
        _key(qtbot, w, Qt.Key.Key_P if i % 2 else Qt.Key.Key_X)
        lst = w.gallery.list
        lst.viewport().repaint(lst.visualRect(lst.currentIndex()))  # the marked cell is redrawn
        assert item.mark is not Mark.NONE
        samples.append((time.perf_counter() - t0) * 1000)
    p95 = _p95(samples)
    RESULTS["P3 key → mark visible p95"] = f"{p95:.0f} ms"
    assert p95 <= 50


def test_p7_fingerprint_lookup(seeded_store_path: Path, big_folder: Path) -> None:
    store = SessionStore(seeded_store_path)
    from laica.core.scanner import scan_folder

    session = store.open(big_folder, scan_folder(big_folder))
    for i, it in enumerate(session.items):
        it.fingerprint = f"07{i:062d}"  # 1,000 items matching one of the 50 sessions
    t0 = time.perf_counter()
    match = store.find_session_match(big_folder, session.items)
    elapsed = (time.perf_counter() - t0) * 1000
    store.close()
    RESULTS["P7 fingerprint lookup"] = f"{elapsed:.0f} ms"
    assert match is not None and match.source_folder == "/archive/session-07"
    assert elapsed <= 500


def test_zz_report() -> None:
    """Print the measured values (run last)."""
    for name, value in RESULTS.items():
        print(f"{name:32s} {value}")
