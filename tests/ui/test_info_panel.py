"""Photo information panel in the large view (US4, FR-022, FR-023; T037)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.models import Mark
from laica.core.session_store import SessionStore
from laica.ui.main_window import MainWindow
from laica.ui.shortcuts import ActionRegistry
from tests.helpers.raw_fixtures import EXPOSURE, ExifInfo, write_jpeg
from tests.ui.conftest import open_and_wait, press


def _folder(tmp_path: Path) -> Path:
    folder = tmp_path / "shoot"
    folder.mkdir()
    write_jpeg(folder / "A.JPG", exif=EXPOSURE)
    write_jpeg(folder / "B.JPG", exif=ExifInfo(subsec="43"))  # no exposure tags
    write_jpeg(folder / "C.JPG", exif=ExifInfo(subsec="44", iso=1600))
    return folder


def _open(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, _folder(tmp_path))
    window.gallery.list.select_row(0)
    window.open_loupe()


def test_no_exposure_reads_during_load(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    window.store.set_setting("loupe.info_panel", "true")
    open_and_wait(qtbot, window, _folder(tmp_path))
    assert window.exposure_requests == 0


def test_toggle_and_values(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    _open(qtbot, window, tmp_path)
    assert window.loupe.info is None
    press(qtbot, window, Qt.Key.Key_I)
    info = window.loupe.info
    assert info is not None
    assert info.value("File") == "A.JPG"
    assert info.value("Position") == "1 of 3"
    qtbot.waitUntil(lambda: window.loupe.info is not None and window.loupe.info.value("Lens") != "…",
                    timeout=5000)
    info = window.loupe.info
    assert info.value("Camera") == "LAICA Test Synthetic One"
    assert info.value("Lens") == "LAICA 50mm F1.8"
    assert info.value("Shutter") == "1/250 s"
    assert info.value("Aperture") == "f/2.8"
    assert info.value("ISO") == "ISO 400"
    assert info.value("Focal length") == "50 mm"
    assert info.value("Exposure") == "+0.7 EV"
    press(qtbot, window, Qt.Key.Key_I)
    assert window.loupe.info is None


def test_follows_navigation_and_decisions(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    _open(qtbot, window, tmp_path)
    window.store.set_setting("auto_advance", "false")
    press(qtbot, window, Qt.Key.Key_I)
    press(qtbot, window, Qt.Key.Key_Right)
    qtbot.waitUntil(lambda: window.loupe.info.value("Lens") != "…", timeout=5000)
    info = window.loupe.info
    assert info.value("File") == "B.JPG" and info.value("Position") == "2 of 3"
    assert info.value("Lens") == "—" and info.value("ISO") == "—"
    press(qtbot, window, Qt.Key.Key_P)
    press(qtbot, window, Qt.Key.Key_3)
    assert window.model.item(window.loupe.key).mark is Mark.KEEP
    assert window.loupe.info.value("Mark") == "Keep"
    assert window.loupe.info.value("Rating") == "★★★☆☆"


def test_state_is_remembered(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    _open(qtbot, window, tmp_path)
    press(qtbot, window, Qt.Key.Key_I)
    assert window.store.get_bool("loupe.info_panel")
    w2 = MainWindow(window.store, ActionRegistry())
    qtbot.addWidget(w2)
    assert w2.info_panel_on
    assert isinstance(window.store, SessionStore)
