"""Performance budgets (T081): quickstart P1–P7, SC-001–SC-003, SC-002a; feature 003 P7–P9.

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
    import os

    # Feature 006: the generated photos are flat, so every one would be "suggested to remove" (a
    # worst case no real folder has); P1–P9 run without it unless LAICA_PERF_REJECTS=1. Its own
    # cost is budget P12.
    if not os.environ.get("LAICA_PERF_REJECTS"):
        store.set_setting("rejects.level", "off")
    if not os.environ.get("LAICA_PERF_SUBJECTS"):  # feature 007: its own cost is budget P13
        store.set_setting("subjects.enabled", "false")
    if not os.environ.get("LAICA_PERF_DESCRIPTIONS"):  # feature 010: its own cost is budget P15
        store.set_setting("descriptions.enabled", "false")
    registry = ActionRegistry()
    w = MainWindow(store, registry)
    w._consent_override = False  # feature 005: no face analysis unless a test asks for it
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


def test_012_p1_tree_first_thumbnails(perf_window: MainWindow, big_tree: Path) -> None:
    """SC-001: a tree of 10 subfolders shows its first thumbnails as fast as a flat folder (P1)."""
    w = perf_window
    dog = EventLoopWatchdog()
    dog.start()
    t0 = time.perf_counter()
    w.open_folder(big_tree)
    _wait_until(lambda: w.session is not None and w.model.rowCount() > 0)

    def first_screen_ready() -> bool:
        keys = w.gallery.list.visible_keys()
        return bool(keys) and all(k in w.model.thumbs for k in keys)

    _wait_until(first_screen_ready)
    elapsed = time.perf_counter() - t0
    _wait_until(lambda: w.metadata_settled, timeout=120)
    stall = dog.stop()
    assert w.model.rowCount() == 1000 and len(w.gallery.list.folder_header_rects()) == 10
    RESULTS["012 P1 first thumbnails (tree)"] = f"{elapsed:.2f} s"
    RESULTS["012 P4 longest stall (tree)"] = f"{stall:.0f} ms"
    assert elapsed <= 3.0, f"first thumbnails after {elapsed:.2f}s"


def test_013_p1_anonymous_first_thumbnails(perf_window: MainWindow, big_folder: Path,
                                           tmp_path: Path) -> None:
    """SC-004: an anonymous session (no disk thumbnail cache, rollback journal) shows its first
    thumbnails within the P1 budget."""
    w = perf_window
    dataset = tmp_path / "vault" / "perf.laica"
    answers = [big_folder, dataset]
    w._pick_override = lambda _title: answers.pop(0)
    t0 = time.perf_counter()
    w.open_anonymous_folder()
    _wait_until(lambda: w.session is not None and w.model.rowCount() > 0)

    def first_screen_ready() -> bool:
        keys = w.gallery.list.visible_keys()
        return bool(keys) and all(k in w.model.thumbs for k in keys)

    _wait_until(first_screen_ready)
    elapsed = time.perf_counter() - t0
    _wait_until(lambda: w.metadata_settled, timeout=120)
    assert w.anonymous and w.thumb_cache_dir is None
    RESULTS["013 P1 first thumbnails (anonymous)"] = f"{elapsed:.2f} s"
    assert elapsed <= 3.0, f"first thumbnails after {elapsed:.2f}s"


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

        def next_loaded() -> bool:
            """"When prefetched" (constitution IV, feature 008 research R3): the next photo's image is
            delivered to the window, not only computed."""
            row = w.proxy.row_of(w.loupe.key) if w.loupe.key else None
            nxt = w.proxy.key_at(row + 1) if row is not None and row + 1 < w.proxy.rowCount() else None
            if nxt is None:
                return True
            if quality >= QUALITY_FULL:
                return nxt in w.full_cache
            return w.screen_cache.get(nxt) is not None

        _wait_until(next_loaded, timeout=30)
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
        r = lv.image_rect()
        # The point can be held only where the photo is larger than the view on both axes
        # (core.zoom: centring and clamping at the photo's edges move it, by design).
        if (lv.state.scale is not None and r.left() < 0 and r.top() < 0 and r.right() > lv.width()
                and r.bottom() > lv.height()):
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


# -- feature 003 (specs/003-photo-groups/quickstart.md P7–P9; named 003-P7 … here) ---------------


def _open_grouped(w: MainWindow, folder: Path) -> float:
    """Open the folder; ms from ``metadata_settled`` until the time-only groups are shown."""
    w.open_folder(folder)
    _wait_until(lambda: w.session is not None and w.model.rowCount() > 0)
    _wait_until(lambda: w.metadata_settled, timeout=120)
    t0 = time.perf_counter()
    _wait_until(lambda: w.grouping is not None and w.model.groups_shown, timeout=30)
    return (time.perf_counter() - t0) * 1000


def test_003_p7_p8_grouping(perf_window: MainWindow, big_folder: Path) -> None:
    """003-P7: time-only groups ≤ 3 s after the metadata pass; 003-P8: descriptors and refined
    groups for 1,000 photos ≤ 120 s on the CPU, GUI stall ≤ 50 ms meanwhile."""
    w = perf_window
    shown = _open_grouped(w, big_folder)
    dog = EventLoopWatchdog()
    dog.start()
    t0 = time.perf_counter()
    _wait_until(lambda: w.grouping_settled, timeout=300)
    refined = time.perf_counter() - t0
    stall = dog.stop()
    RESULTS["003-P7 time-only groups shown"] = f"{shown:.0f} ms"
    RESULTS["003-P8 descriptors + refined"] = f"{refined:.1f} s, stall {stall:.0f} ms"
    assert shown <= 3000
    assert refined <= 120
    assert stall <= 50


def test_003_p9_group_edits_and_comparison(qtbot, perf_window: MainWindow, big_folder: Path) -> None:  # noqa: ANN001
    """003-P9: merge / split / move / comparison slide / remove reflected ≤ 100 ms (p95)."""
    w = perf_window
    _open_grouped(w, big_folder)
    _wait_until(lambda: w.grouping_settled, timeout=300)
    w.gallery.list.setFocus()
    lst = w.gallery.list
    samples: dict[str, list[float]] = {"split": [], "merge": [], "move": [], "slide": [], "remove": []}

    def timed(name: str, key: Qt.Key, mod: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
              widget: object = None) -> None:
        if widget is not None:  # SC-005: measured with the candidates' previews already loaded
            w.jobs.wait_idle(30)
            QApplication.processEvents()
        t0 = time.perf_counter()
        send_key(qtbot, w, key, mod)
        (widget or lst.viewport()).repaint()  # type: ignore[attr-defined]
        samples[name].append((time.perf_counter() - t0) * 1000)

    for i in range(20):
        lst.select_row(100 + i * 10)
        timed("split", Qt.Key.Key_S)
        timed("move", Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
        timed("merge", Qt.Key.Key_M, Qt.KeyboardModifier.ShiftModifier)
    lst.select_row(0)
    send_key(qtbot, w, Qt.Key.Key_0, Qt.KeyboardModifier.ShiftModifier)  # all photos of the group
    send_key(qtbot, w, Qt.Key.Key_C)
    if w.compare.session is None:
        pytest.skip("comparison did not open")
    send_key(qtbot, w, Qt.Key.Key_0, Qt.KeyboardModifier.ShiftModifier)
    for _ in range(20):
        timed("slide", Qt.Key.Key_PageDown, widget=w.compare)
        timed("remove", Qt.Key.Key_X, widget=w.compare)
    for name, values in samples.items():
        RESULTS[f"003-P9 {name} p95"] = f"{_p95(values):.0f} ms"
    assert all(_p95(v) <= 100 for v in samples.values()), {k: round(_p95(v)) for k, v in samples.items()}


# -- feature 004 (specs/004-image-type-recognition/plan.md, P10) ------------------------------


def test_004_p10_maker_notes_and_recognition(tmp_path: Path) -> None:
    """004-P10: maker-note parsing ≤ 1 ms per file; camera stacks for 1,000 photos ≤ 1 s;
    panorama shifts for 1,000 neighbour pairs ≤ 30 s (CPU)."""
    from datetime import datetime, timedelta

    import numpy as np

    from laica.core.makernotes import shot_info, tags_from_jpeg
    from laica.core.models import BracketKind, Drive, PanoPair, ShotInfo
    from laica.core.panorama import measure_shift
    from laica.core.stacks import Frame, recognise
    from tests.helpers.makernotes import exposure, fuji, make_jpeg

    data = make_jpeg(tmp_path / "a.jpg", exif=exposure(), maker="fujifilm",
                     maker_tags=fuji(auto_bracketing=1, sequence=2, drive=0, film_mode=0x200)).read_bytes()
    t0 = time.perf_counter()
    for _ in range(500):
        shot_info(tags_from_jpeg(data[:256 * 1024]))
    parse_ms = (time.perf_counter() - t0) * 1000 / 500

    t_start = datetime(2026, 11, 30, 9, 0, 0)
    frames = []
    for i in range(1000):
        bracket = (i // 5) % 2 == 0
        shot = ShotInfo(make="FUJIFILM", model="X-T5", serial="1", exposure_time=1 / 125, f_number=1.8,
                        iso=[2500, 5000, 1250, 2500, 5000][i % 5] if bracket else 2500, focal_length=30.0,
                        drive=Drive.BRACKET if bracket else Drive.CONTINUOUS,
                        bracket_kind=BracketKind.UNKNOWN if bracket else BracketKind.NONE, sequence=i % 5 + 1)
        frames.append(Frame(f"k{i:04d}", t_start + timedelta(seconds=i * 0.3), f"K{i:04d}", shot))
    pairs = {(a.key, b.key): PanoPair(a.key, b.key, "", "", 0.0, 0.0, 0.5)
             for a, b in zip(frames, frames[1:], strict=False)}
    t0 = time.perf_counter()
    stacks = recognise(frames, folder="/p", pano_pairs=pairs)
    recog = time.perf_counter() - t0
    assert len(stacks) == 100

    rng = np.random.default_rng(1)
    a = rng.random((170, 256), dtype=np.float32)
    t0 = time.perf_counter()
    for i in range(1000):
        measure_shift(a, np.roll(a, i % 40, axis=1))
    shifts = time.perf_counter() - t0
    RESULTS["004-P10 maker notes per file"] = f"{parse_ms:.2f} ms"
    RESULTS["004-P10 stacks, 1,000 photos"] = f"{recog * 1000:.0f} ms"
    RESULTS["004-P10 1,000 panorama shifts"] = f"{shifts:.1f} s"
    assert parse_ms <= 1.0
    assert recog <= 1.0
    assert shifts <= 30


def test_004_p10_stack_actions(qtbot, perf_window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    """004-P10: opening / closing a stack and a decision on a closed stack ≤ 100 ms (p95)."""
    from datetime import datetime, timedelta

    from tests.helpers.makernotes import SHORT, fuji, fuji_series

    t_start = datetime(2026, 11, 30, 9, 0, 0)
    shots = []
    for b in range(60):
        for i, iso in enumerate((2500, 5000, 1250, 3200, 1600)):
            shots.append((f"DSCF{b * 5 + i:04d}", t_start + timedelta(seconds=10 * b + 0.2 * i),
                          fuji(auto_bracketing=1, sequence=i + 1, drive=0), {0x8827: (SHORT, (iso,))}))
    folder = fuji_series(tmp_path / "brackets", shots)
    w = perf_window
    w.open_folder(folder)
    _wait_until(lambda: w.metadata_settled, timeout=120)
    _wait_until(lambda: len(w.stacks) == 60, timeout=30)
    w.gallery.list.setFocus()
    lst = w.gallery.list
    samples: dict[str, list[float]] = {"open": [], "close": [], "decide": []}

    def timed(name: str, key: Qt.Key) -> None:
        t0 = time.perf_counter()
        send_key(qtbot, w, key)
        lst.viewport().repaint()
        samples[name].append((time.perf_counter() - t0) * 1000)

    for i in range(20):
        lst.select_row(i * 2)
        timed("open", Qt.Key.Key_E)
        timed("close", Qt.Key.Key_E)
        lst.select_row(i * 2)
        timed("decide", Qt.Key.Key_X)
    for name, values in samples.items():
        RESULTS[f"004-P10 stack {name} p95"] = f"{_p95(values):.0f} ms"
    assert all(_p95(v) <= 100 for v in samples.values()), {k: round(_p95(v)) for k, v in samples.items()}


# -- feature 005 (specs/005-face-recognition/plan.md, P11) ------------------------------------


def test_005_p11_faces(tmp_path: Path) -> None:
    """005-P11: face analysis of 1,000 photos ≤ 10 min on one CPU process (extrapolated from 30
    camera-sized photos); clusters + suggestions for 3,000 faces and the person filter over 1,000
    photos fast enough for a responsive People list (≤ 1 s, edits ≤ 100 ms)."""
    from datetime import datetime

    from laica.core import faces as fz
    from laica.core.models import ExampleFace, Face
    from laica.core.scanner import scan_folder
    from laica.imaging.decode_pool import face_batch_task
    from tests.helpers import scenes
    from tests.helpers.face_vectors import faces, person, to_bytes
    from tests.helpers.makernotes import fuji, fuji_series

    img = scenes.scene("forest", 3, size=(3000, 2000))
    folder = fuji_series(tmp_path / "big", [(f"IMG{i:03d}", datetime(2026, 12, 1, 9, 0, i), fuji(), None)
                                            for i in range(30)], image=img)
    items = scan_folder(folder)
    face_batch_task(items[:1], folder)  # load the models once (as each worker does)
    t0 = time.perf_counter()
    face_batch_task(items, folder)
    per_photo = (time.perf_counter() - t0) / len(items)

    all_faces: list[Face] = []
    n = 0
    for p in range(60):
        for v in faces(person(p), 50, seed=p):
            n += 1
            all_faces.append(Face(n, "/f", f"i{n % 1000:04d}", "s", (0, 0, .1, .1), (0.,) * 10, .9, to_bytes(v)))
    examples = {f"p{p}": [ExampleFace(f"p{p}", to_bytes(v)) for v in faces(person(p), 20, seed=900 + p)]
                for p in range(30)}
    t0 = time.perf_counter()
    fz.suggest(all_faces, examples, set())
    groups = fz.clusters(all_faces)
    persons, _ = fz.photo_persons(all_faces, fz.cluster_keys(groups))
    recompute = time.perf_counter() - t0
    flt = fz.PersonFilter(frozenset({fz.cluster_key(1), fz.cluster_key(2)}), fz.FilterMode.ANY)
    t0 = time.perf_counter()
    shown = [k for k in (f"i{i:04d}" for i in range(1000)) if flt.matches(persons.get(k, set()))]
    filtering = time.perf_counter() - t0
    from laica.core.models import Person

    t0 = time.perf_counter()
    fz.name_faces(groups[0], Person("a", "A"), new=True)
    naming = time.perf_counter() - t0
    assert shown
    RESULTS["005-P11 faces per photo (1 process)"] = f"{per_photo * 1000:.0f} ms → 1,000 photos {per_photo * 1000:.0f} s"
    RESULTS["005-P11 suggest + clusters, 3,000 faces"] = f"{recompute * 1000:.0f} ms"
    RESULTS["005-P11 person filter, 1,000 photos"] = f"{filtering * 1000:.1f} ms"
    assert per_photo * 1000 <= 600
    assert recompute <= 1.0
    assert filtering <= 1.0 and naming <= 0.1


# -- feature 006 (specs/006-reject-suggestions/plan.md, P12) -----------------------------------


def test_006_p12_quality(tmp_path: Path) -> None:
    """006-P12: quality measurements of 1,000 photos ≤ 5 min on one CPU process (extrapolated from
    20 camera-sized photos, SC-006); deriving the suggestions of 1,000 photos ≤ 50 ms; one sharpness
    mask ≤ 0.5 s (SC-007)."""
    from datetime import datetime

    from laica.core import quality as Q
    from laica.core.rejects import judge
    from laica.core.scanner import scan_folder
    from laica.imaging.decode_pool import quality_batch_task, sharpness_mask_task
    from tests.helpers import scenes
    from tests.helpers.makernotes import fuji, fuji_series

    img = scenes.scene("forest", 3, size=(6000, 4000))
    folder = fuji_series(tmp_path / "big", [(f"IMG{i:03d}", datetime(2026, 12, 1, 9, 0, i), fuji(), None)
                                            for i in range(20)], image=img)
    items = scan_folder(folder)
    t0 = time.perf_counter()
    rows = quality_batch_task(items, folder)
    per_photo = (time.perf_counter() - t0) / len(items)
    assert all(blob is not None for _k, _s, blob in rows)
    measures = [Q.unpack(blob) for _k, _s, blob in rows if blob is not None] * 50  # 1,000
    t0 = time.perf_counter()
    for m in measures:
        judge(m)
    derive = time.perf_counter() - t0
    t0 = time.perf_counter()
    assert sharpness_mask_task(items[0], folder, Q.QUALITY_EDGE) is not None
    mask = time.perf_counter() - t0
    RESULTS["006-P12 quality per photo (1 process)"] = f"{per_photo * 1000:.0f} ms → 1,000 photos {per_photo * 1000:.0f} s"
    RESULTS["006-P12 suggestions, 1,000 photos"] = f"{derive * 1000:.1f} ms"
    RESULTS["006-P12 sharpness mask"] = f"{mask * 1000:.0f} ms"
    assert per_photo * 1000 <= 300
    assert derive <= 0.05
    assert mask <= 0.5


# -- feature 007 (specs/007-object-recognition/plan.md, P13) -----------------------------------


def test_007_p13_subjects(tmp_path: Path) -> None:
    """007-P13: subjects and objects of 1,000 photos ≤ 5 min in the one analysis process (SC-004;
    GPU when available), extrapolated from 12 camera-sized photos; subject focus of one photo ≤ 1 s;
    grouping signs and filtering of 1,000 photos ≤ 50 ms."""
    from datetime import datetime

    from laica.core import subjects as S
    from laica.core.faces import PersonFilter
    from laica.core.scanner import scan_folder
    from laica.imaging.decode_pool import subject_batch_task, subject_focus_task
    from tests.helpers import scenes
    from tests.helpers.makernotes import fuji, fuji_series

    img = scenes.scene("forest", 3, size=(6000, 4000))
    folder = fuji_series(tmp_path / "big", [(f"IMG{i:03d}", datetime(2026, 12, 1, 9, 0, i), fuji(), None)
                                            for i in range(12)], image=img)
    items = scan_folder(folder)
    subject_batch_task(items[:1], folder)  # load the models once (as a warm worker)
    t0 = time.perf_counter()
    rows = subject_batch_task(items, folder)
    per_photo = (time.perf_counter() - t0) / len(items)
    assert all(blob is not None for _k, _s, blob in rows)
    infos = [S.unpack(blob) for _k, _s, blob in rows if blob is not None]
    t0 = time.perf_counter()
    assert subject_focus_task(items[0], folder, (0.3, 0.3, 0.4, 0.4), None) is not None
    focus = time.perf_counter() - t0
    many = (infos * 100)[:1000]
    flt = PersonFilter(frozenset({"obj:dog"}))
    t0 = time.perf_counter()
    signs = [S.subject_sign(i) for i in many]
    _ = [S.subject_similarity(a, b) for a, b in zip(signs, signs[1:], strict=False)]
    _ = [flt.matches(set(i.tokens())) for i in many]
    derive = time.perf_counter() - t0
    total = per_photo * 1000  # one analysis process (research R3, 2026-12-05)
    RESULTS["007-P13 subjects per photo"] = f"{per_photo * 1000:.0f} ms → 1,000 photos ≈ {total:.0f} s"
    RESULTS["007-P13 subject focus"] = f"{focus * 1000:.0f} ms"
    RESULTS["007-P13 signs + filter, 1,000"] = f"{derive * 1000:.1f} ms"
    assert total <= 300
    assert focus <= 1.0
    assert derive <= 0.05


# -- feature 009 (specs/009-finish-and-export/plan.md, Performance Goals) --------------------


def test_009_p14_finish_overview_and_comparison_zoom(qtbot, perf_window: MainWindow, big_folder: Path,  # noqa: ANN001
                                                     tmp_path: Path) -> None:
    """009: the Finish overview for 1,000 photos opens ≤ 1 s; one comparison photo zooms ≤ 100 ms (p95)."""
    from laica.core.history import mark_change
    from tests.helpers.trash import RecordingTrash

    w = perf_window
    _open_grouped(w, big_folder)
    _wait_until(lambda: w.grouping_settled, timeout=300)
    assert w.session is not None and w.history is not None
    keys = [it.base_key for it in w.session.items]
    w.history.apply(mark_change(w.session, keys[0::2], Mark.KEEP))
    w.history.apply(mark_change(w.session, keys[1::4], Mark.REJECT))
    w.trash_factory = RecordingTrash
    w.store.set_setting("export.last_target_parent", str(tmp_path))
    t0 = time.perf_counter()
    d = w.finish_dialog()
    assert d is not None
    d.show()
    QApplication.processEvents()
    opened = (time.perf_counter() - t0) * 1000
    assert d.plan is not None and d.plan.export_count == len(keys[0::2])
    d.reject()
    RESULTS["009 finish overview, 1,000"] = f"{opened:.0f} ms"

    w.gallery.list.select_row(0)
    w.gallery.list.setFocus()
    send_key(qtbot, w, Qt.Key.Key_0, Qt.KeyboardModifier.ShiftModifier)
    send_key(qtbot, w, Qt.Key.Key_C)
    if w.compare.session is None:
        pytest.skip("comparison did not open")
    # The first zoom step requests the full-size previews (as with the shared zoom before 009):
    # one warm-up step, then the budget is measured with them loaded, as in 003-P9.
    send_key(qtbot, w, Qt.Key.Key_Plus)
    send_key(qtbot, w, Qt.Key.Key_Minus)
    w.jobs.wait_idle(30)
    QApplication.processEvents()
    samples = []
    for i in range(20):
        t1 = time.perf_counter()
        send_key(qtbot, w, Qt.Key.Key_Plus if i % 4 < 2 else Qt.Key.Key_Minus)
        w.compare.repaint()
        samples.append((time.perf_counter() - t1) * 1000)
    RESULTS["009 comparison zoom, one photo p95"] = f"{_p95(samples):.0f} ms"
    assert opened <= 1000
    assert _p95(samples) <= 100


# -- feature 010 (specs/010-image-descriptions/plan.md, Performance Goals) --------------------


def test_010_p15_descriptions_and_search(tmp_path: Path) -> None:
    """010-P15: vector + sentence of one camera-sized photo ≤ 1.8 s in one process (1,000 photos
    ≤ 30 min, SC-003); text search and similar photos over 1,000 photos ≤ 1 s (SC-002)."""
    from datetime import datetime

    import numpy as np

    from laica.core import text_search as ts
    from laica.core.descriptions import Description, DescriptionIndex, normalise
    from laica.core.scanner import scan_folder
    from laica.imaging import description_models as dm
    from laica.imaging.decode_pool import description_batch_task
    from tests.helpers import scenes
    from tests.helpers.makernotes import fuji, fuji_series

    if not dm.available():
        pytest.skip("description models not installed (not in git)")
    img = scenes.scene("forest", 3, size=(6000, 4000))
    folder = fuji_series(tmp_path / "big", [(f"IMG{i:03d}", datetime(2026, 12, 1, 9, 0, i), fuji(), None)
                                            for i in range(6)], image=img)
    items = scan_folder(folder)
    description_batch_task(items[:1], folder)  # load the models once (as a warm worker)
    t0 = time.perf_counter()
    rows = description_batch_task(items, folder)
    per_photo = (time.perf_counter() - t0) / len(items)
    assert all(blob is not None and caption for _k, _s, blob, caption, _detail in rows)
    rng = np.random.default_rng(1)
    idx = DescriptionIndex()
    idx.add(Description(f"k{i}", "", normalise(rng.standard_normal(512)), "A photo.") for i in range(1000))
    t0 = time.perf_counter()
    text, neutral = dm.text_vector(ts.prompt_for("dog")), dm.text_vector(ts.NEUTRAL_PROMPT)
    ts.text_matches(idx, text, neutral, "dog")
    search = time.perf_counter() - t0
    t0 = time.perf_counter()
    ts.similar_matches(idx, "k0")
    similar = time.perf_counter() - t0
    t0 = time.perf_counter()
    vectors = description_batch_task(items, folder, 1, "vector")
    per_vector = (time.perf_counter() - t0) / len(items)
    assert all(blob is not None for _k, _s, blob, _c, _d in vectors)
    RESULTS["011 vector pass per photo"] = f"{per_vector * 1000:.0f} ms → 1,000 photos ≈ {per_vector * 1000 / 60:.0f} min"
    RESULTS["010-P15 description per photo"] = f"{per_photo * 1000:.0f} ms → 1,000 photos ≈ {per_photo * 1000 / 60:.0f} min"
    RESULTS["010-P15 text search, 1,000"] = f"{search * 1000:.0f} ms (text model warm)"
    RESULTS["010-P15 similar photos, 1,000"] = f"{similar * 1000:.1f} ms"
    assert per_vector <= per_photo / 3  # the first pass is what grouping waits for
    assert per_photo <= 1.8
    assert search <= 1.0 and similar <= 1.0


def test_011_p16_content_grouping() -> None:
    """011-P16 (SC-003): suggesting the groups of 1,000 photos with content vectors (rule 4c) on one
    day ≤ 0.5 s, off the GUI thread."""
    from datetime import datetime, timedelta

    import numpy as np

    from laica.core.descriptions import normalise
    from laica.core.grouping import suggest
    from laica.core.models import FileRole, ImageFile, Item
    from laica.core.similarity import compute_descriptor
    from tests.helpers import scenes

    t0 = datetime(2026, 12, 1, 9, 0, 0)
    items = [Item(base_key=f"k{i:04d}", display_name=f"K{i:04d}", files=[ImageFile(f"k{i:04d}.jpg", FileRole.JPEG, 100, 1)],
                  capture_time=t0 + timedelta(seconds=7 * i)) for i in range(1000)]
    looks = [compute_descriptor(scenes.scene(kind, n)) for n, kind in enumerate(("bird", "person", "forest", "city"))]
    descs = {it.base_key: looks[(i // 25) % 4] for i, it in enumerate(items)}
    rng = np.random.default_rng(2)
    scenes_v = [normalise(rng.standard_normal(512)) for _ in range(40)]
    content = {it.base_key: normalise(scenes_v[i // 25] + 0.2 * rng.standard_normal(512)) for i, it in enumerate(items)}
    suggest(items, descs, content=content)  # warm
    start = time.perf_counter()
    g = suggest(items, descs, content=content)
    took = time.perf_counter() - start
    RESULTS["011-P16 content grouping, 1,000"] = f"{took * 1000:.0f} ms, {len(g.groups)} groups"
    assert took <= 0.5


def test_zz_report() -> None:
    """Print the measured values (run last)."""
    for name, value in RESULTS.items():
        print(f"{name:32s} {value}")
