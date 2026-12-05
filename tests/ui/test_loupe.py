"""Large view (T065): open/close, navigation, marking, zoom, pan, carry-over, notices (V7, V17–V21)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

from laica.core.models import DevelopState, Mark
from laica.ui.main_window import GALLERY_PAGE, LOUPE_PAGE, MainWindow
from tests.helpers.raw_fixtures import ExifInfo, make_dng, write_jpeg
from tests.ui.conftest import open_and_wait, press

SHIFT = Qt.KeyboardModifier.ShiftModifier


def _open_loupe(qtbot, window: MainWindow, row: int = 0) -> None:  # noqa: ANN001
    window.gallery.list.setFocus()
    window.gallery.list.select_row(row)
    press(qtbot, window, Qt.Key.Key_Return)
    assert window.stack.currentIndex() == LOUPE_PAGE
    qtbot.waitUntil(lambda: window.loupe.image is not None, timeout=5000)


def _big_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "big"
    folder.mkdir()
    for i in range(4):
        write_jpeg(folder / f"B_{i}.JPG", 3000, 2000, exif=ExifInfo(subsec=f"{i:02d}", orientation=1))
    return folder


def test_open_navigate_and_return(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _open_loupe(qtbot, window, 1)
    k1 = window.proxy.key_at(1)
    assert window.loupe.key == k1
    press(qtbot, window, Qt.Key.Key_Right)
    assert window.loupe.key == window.proxy.key_at(2)
    press(qtbot, window, Qt.Key.Key_Left)
    press(qtbot, window, Qt.Key.Key_Left)
    assert window.loupe.key == window.proxy.key_at(0)
    press(qtbot, window, Qt.Key.Key_End)
    last = window.proxy.key_at(window.proxy.rowCount() - 1)
    assert window.loupe.key == last
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.stack.currentIndex() == GALLERY_PAGE
    assert window.gallery.list.current_key() == last


def test_space_toggles(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.gallery.list.setFocus()
    window.gallery.list.select_row(0)
    press(qtbot, window, Qt.Key.Key_Space)
    assert window.stack.currentIndex() == LOUPE_PAGE
    press(qtbot, window, Qt.Key.Key_Space)
    assert window.stack.currentIndex() == GALLERY_PAGE


def test_marking_in_large_view(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    _open_loupe(qtbot, window, 0)
    k0, k1 = window.proxy.key_at(0), window.proxy.key_at(1)
    press(qtbot, window, Qt.Key.Key_X)
    assert window.model.item(k0).mark is Mark.REJECT
    assert window.loupe.key == k1  # auto-advanced
    press(qtbot, window, Qt.Key.Key_U)
    assert window.model.item(k1).mark is Mark.NONE


def test_zoom_levels_and_pan(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = _big_folder(tmp_path)
    open_and_wait(qtbot, window, folder)
    window.resize(1200, 800)
    _open_loupe(qtbot, window, 0)
    lv = window.loupe
    assert lv.fit() < 0.5  # all stops are larger than fit
    press(qtbot, window, Qt.Key.Key_Plus)
    assert lv.state.scale == 0.5
    press(qtbot, window, Qt.Key.Key_Equal)
    assert lv.state.scale == 0.75
    press(qtbot, window, Qt.Key.Key_Minus)
    press(qtbot, window, Qt.Key.Key_Minus)
    assert lv.state.scale is None
    press(qtbot, window, Qt.Key.Key_Z)
    assert lv.state.scale == 1.0
    before = lv.state.center
    press(qtbot, window, Qt.Key.Key_Right, SHIFT)
    assert lv.state.center[0] > before[0]
    assert lv.state.center[1] == before[1]
    # Zoom and relative position carry over to the next item (burst comparison).
    center = lv.state.center
    press(qtbot, window, Qt.Key.Key_Right)
    assert lv.key == window.proxy.key_at(1)
    assert lv.state.scale == 1.0 and lv.state.center == center
    # Full-resolution previews arrive for the zoomed view.
    qtbot.waitUntil(lambda: lv.key in window.full_cache, timeout=5000)
    press(qtbot, window, Qt.Key.Key_Z)
    assert lv.state.scale is None


def test_zoom_centers_on_pointer(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = _big_folder(tmp_path)
    open_and_wait(qtbot, window, folder)
    window.resize(1200, 800)
    _open_loupe(qtbot, window, 0)
    lv = window.loupe
    rect = lv.image_rect()
    anchor = QPointF(rect.x() + rect.width() * 0.25, rect.y() + rect.height() * 0.5)
    lv.toggle_zoom(anchor)
    cx, cy = lv.state.center
    assert abs(cx - 0.25) < 0.05 and abs(cy - 0.5) < 0.05


def test_small_preview_notice_without_processing(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = tmp_path / "raw"
    folder.mkdir()
    make_dng(folder / "small-preview.DNG", width=2400, height=1600, preview_size=(320, 213))
    open_and_wait(qtbot, window, folder)
    window.resize(1000, 700)
    _open_loupe(qtbot, window, 0)
    press(qtbot, window, Qt.Key.Key_Z)
    lv = window.loupe
    qtbot.waitUntil(lambda: lv.full_preview_known, timeout=5000)
    assert not lv.state.source_is_full_resolution  # → "Preview resolution" notice
    assert lv.state.develop_state is DevelopState.IDLE  # setting is off by default
    assert window._raw_dev is None


def test_full_raw_processing_when_enabled(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = tmp_path / "raw"
    folder.mkdir()
    make_dng(folder / "small-preview.DNG", width=2400, height=1600, preview_size=(320, 213))
    window.store.set_setting("full_raw_zoom", "true")
    open_and_wait(qtbot, window, folder)
    window.resize(1000, 700)
    _open_loupe(qtbot, window, 0)
    lv = window.loupe
    press(qtbot, window, Qt.Key.Key_Z)
    center = lv.state.center
    qtbot.waitUntil(lambda: lv.state.develop_state is DevelopState.READY, timeout=60000)
    assert lv.state.source_is_full_resolution
    assert lv.image is not None and lv.image.width() == 2400
    assert lv.state.scale == 1.0 and lv.state.center == center


def test_settings_dialog_toggles(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    from laica.ui.settings_dialog import SettingsDialog

    d = SettingsDialog(window, window.store)
    assert not d.full_raw.isChecked()
    d.full_raw.setChecked(True)
    d.auto_advance.setChecked(False)
    assert window.store.get_bool("full_raw_zoom") is True
    assert window.store.get_bool("auto_advance") is False
    d.close()
    QApplication.processEvents()


def test_analysis_waits_for_the_large_views_photos(qtbot, window: MainWindow, sample_folder) -> None:  # noqa: ANN001
    """Feature 008 (T010, research R3): with the large view open and its photos not loaded yet, the
    grouping analysis waits; it starts once they are there."""
    from tests.ui.conftest import open_and_wait

    open_and_wait(qtbot, window, sample_folder)
    window.gallery.list.select_row(0)
    window.open_loupe()
    qtbot.waitUntil(lambda: not window._viewer_waiting(), timeout=10000)  # noqa: SLF001
    key = window.loupe.key
    assert key is not None
    window.screen_cache.discard(key)  # its photo is not loaded (yet)
    window.descriptors.clear()  # pretend the analysis has not run yet
    started: list[bool] = []
    window.queue_descriptors = lambda: started.append(True)  # type: ignore[method-assign]
    assert window._viewer_waiting()  # noqa: SLF001
    window.start_grouping()
    assert window._desc_deferred and started == [] and not window.grouping_settled  # noqa: SLF001
    window._resume_analysis()  # noqa: SLF001 - what a delivered preview (or the timeout) does
    assert started == [True] and not window._desc_deferred  # noqa: SLF001
