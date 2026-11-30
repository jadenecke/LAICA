"""Wheel, trackpad and pinch zoom in the large view (US2, contracts/pointer-input.md; T019)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QNativeGestureEvent, QPointingDevice, QWheelEvent
from PySide6.QtWidgets import QApplication

from laica.ui.loupe_view import LoupeView
from laica.ui.main_window import MainWindow
from tests.helpers.raw_fixtures import ExifInfo, write_jpeg
from tests.ui.conftest import open_and_wait, press

NO_MOD = Qt.KeyboardModifier.NoModifier
MOD = Qt.KeyboardModifier.ControlModifier


def _folder(tmp_path: Path, n: int = 3) -> Path:
    folder = tmp_path / "big"
    folder.mkdir()
    for i in range(n):
        write_jpeg(folder / f"IMG_{i:04d}.JPG", 3000, 2000, exif=ExifInfo(subsec=f"{i:02d}", orientation=1))
    return folder


@pytest.fixture
def loupe(qtbot, window: MainWindow, tmp_path: Path) -> LoupeView:  # noqa: ANN001
    open_and_wait(qtbot, window, _folder(tmp_path))
    window.resize(1200 + window.sidebar.width(), 800)  # large view ≈ 1200 px wide beside the sidebar
    window.gallery.list.select_row(0)
    window.open_loupe()
    qtbot.waitUntil(lambda: window.loupe.image is not None, timeout=5000)
    QApplication.processEvents()
    return window.loupe


def _mouse_wheel(lv: LoupeView, pos: QPointF, notches: float, mods: Qt.KeyboardModifier = NO_MOD) -> None:
    ev = QWheelEvent(pos, lv.mapToGlobal(pos), QPoint(), QPoint(0, int(120 * notches)),
                     Qt.MouseButton.NoButton, mods, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(lv, ev)


def _trackpad(lv: LoupeView, pos: QPointF, dx: int, dy: int, mods: Qt.KeyboardModifier = NO_MOD) -> None:
    ev = QWheelEvent(pos, lv.mapToGlobal(pos), QPoint(dx, dy), QPoint(dx * 3, dy * 3),
                     Qt.MouseButton.NoButton, mods, Qt.ScrollPhase.ScrollUpdate, False)
    QApplication.sendEvent(lv, ev)


def _pinch(lv: LoupeView, pos: QPointF, value: float) -> None:
    ev = QNativeGestureEvent(Qt.NativeGestureType.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(),
                             2, pos, pos, lv.mapToGlobal(pos), value, QPointF(), 0)
    QApplication.sendEvent(lv, ev)


def _image_point(lv: LoupeView, rel: tuple[float, float]) -> QPointF:
    r = lv.image_rect()
    return QPointF(r.x() + rel[0] * r.width(), r.y() + rel[1] * r.height())


def _rel(lv: LoupeView, pos: QPointF) -> tuple[float, float]:
    r = lv.image_rect()
    return (pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height()


def test_mouse_wheel_zooms_at_pointer(loupe: LoupeView) -> None:
    fit = loupe.scale()
    pos = _image_point(loupe, (0.3, 0.4))
    rel = _rel(loupe, pos)
    _mouse_wheel(loupe, pos, 1)
    assert loupe.state.scale == pytest.approx(fit * 2 ** 0.25, rel=0.02)
    p = _image_point(loupe, rel)
    assert abs(p.x() - pos.x()) <= 2 and abs(p.y() - pos.y()) <= 2
    _mouse_wheel(loupe, pos, 1, MOD)  # with Mod: same
    assert loupe.state.scale == pytest.approx(fit * 2 ** 0.5, rel=0.02)
    _mouse_wheel(loupe, pos, -2)
    assert loupe.state.scale is None  # back to fit


def test_zoom_limits(loupe: LoupeView) -> None:
    pos = QPointF(600, 400)
    for _ in range(40):
        _mouse_wheel(loupe, pos, 1)
    assert loupe.state.scale == 2.0
    for _ in range(40):
        _mouse_wheel(loupe, pos, -1)
    assert loupe.state.scale is None


def test_trackpad_swipe_pans_only_when_zoomed(loupe: LoupeView) -> None:
    pos = QPointF(600, 400)
    _trackpad(loupe, pos, 0, -40)
    assert loupe.state.scale is None and loupe.state.center == (0.5, 0.5)  # at fit: nothing
    loupe.set_scale(1.0)
    before = loupe.state.center
    _trackpad(loupe, pos, 0, -40)  # content moves up → we look further down
    assert loupe.state.center[1] > before[1]
    assert loupe.state.scale == 1.0


def test_mod_trackpad_zooms(loupe: LoupeView) -> None:
    _trackpad(loupe, QPointF(600, 400), 0, 100, MOD)
    assert loupe.state.scale is not None and loupe.state.scale > loupe.fit()


def test_pinch_zooms_at_fingers(loupe: LoupeView) -> None:
    pos = _image_point(loupe, (0.7, 0.6))
    rel = _rel(loupe, pos)
    for _ in range(5):
        _pinch(loupe, pos, 0.2)
    assert loupe.state.scale == pytest.approx(loupe.fit() * 1.2 ** 5, rel=0.02)
    p = _image_point(loupe, rel)
    assert abs(p.x() - pos.x()) <= 2 and abs(p.y() - pos.y()) <= 2


def test_zoom_label_shown(qtbot, loupe: LoupeView) -> None:  # noqa: ANN001
    _mouse_wheel(loupe, QPointF(600, 400), 1)
    assert loupe.zoom_label_visible
    qtbot.waitUntil(lambda: not loupe.zoom_label_visible, timeout=3000)


def test_keys_step_from_gesture_scale(qtbot, window: MainWindow, loupe: LoupeView) -> None:  # noqa: ANN001
    loupe.set_scale(0.63)
    press(qtbot, window, Qt.Key.Key_Plus)
    assert loupe.state.scale == 0.75
    loupe.set_scale(0.63)
    press(qtbot, window, Qt.Key.Key_Minus)
    assert loupe.state.scale == 0.5
    press(qtbot, window, Qt.Key.Key_Z)
    assert loupe.state.scale is None
    press(qtbot, window, Qt.Key.Key_Z)
    assert loupe.state.scale == 1.0


def test_gesture_zoom_carries_to_next_item(qtbot, window: MainWindow, loupe: LoupeView) -> None:  # noqa: ANN001
    _mouse_wheel(loupe, QPointF(500, 300), 3)
    scale, center = loupe.state.scale, loupe.state.center
    press(qtbot, window, Qt.Key.Key_Right)
    assert loupe.key == window.proxy.key_at(1)
    assert loupe.state.scale == scale and loupe.state.center == center


def test_smooth_repaint_after_gesture(qtbot, loupe: LoupeView) -> None:  # noqa: ANN001
    _mouse_wheel(loupe, QPointF(600, 400), 1)
    assert loupe.interacting
    qtbot.waitUntil(lambda: not loupe.interacting, timeout=2000)
