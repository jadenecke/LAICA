"""The information sidebar (folder, progress, filter, photo info, view) and the centred gallery."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QApplication

from laica.core.models import Mark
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


def _open_loupe(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, _folder(tmp_path))
    window.gallery.list.select_row(0)
    window.open_loupe()


def _value(window: MainWindow, label: str) -> str:
    return window.sidebar.photo_values[label].full_text()


def test_no_exposure_reads_during_load(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    calls: list[bool] = []
    original = window._request_exposure

    def spy(keys: list[str]) -> None:
        calls.append(window.metadata_settled)
        original(keys)

    window._request_exposure = spy  # type: ignore[method-assign]
    open_and_wait(qtbot, window, _folder(tmp_path))
    qtbot.waitUntil(lambda: _value(window, "Lens") != "…", timeout=5000)
    assert calls and all(calls)  # requested, but only once the load had settled


def test_shown_by_default_and_toggle_is_remembered(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, _folder(tmp_path))
    assert not window.sidebar.isHidden()
    press(qtbot, window, Qt.Key.Key_I)
    assert window.sidebar.isHidden() and not window.store.get_bool("view.sidebar")
    w2 = MainWindow(window.store, ActionRegistry())
    qtbot.addWidget(w2)
    assert w2.sidebar.isHidden()
    press(qtbot, window, Qt.Key.Key_I)
    assert not window.sidebar.isHidden() and window.store.get_bool("view.sidebar")


def test_folder_and_progress(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    assert window.sidebar.folder_name.full_text() == "No folder open"
    folder = _folder(tmp_path)
    open_and_wait(qtbot, window, folder)
    sb = window.sidebar
    assert sb.folder_name.full_text() == "shoot"
    assert sb.folder_path.full_text() == str(folder.resolve())
    assert sb.folder_count.text() == "3 photos"
    window.gallery.list.select_row(0)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_P)
    assert sb.count_labels["Kept"].text() == "1" and sb.progress.value() == 1 and sb.progress.maximum() == 3
    assert sb.progress_text.text() == "1 of 3 decided"


def test_photo_info_in_gallery(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, _folder(tmp_path))
    window.gallery.list.select_row(0)
    assert _value(window, "File") == "A.JPG" and _value(window, "Position") == "1 of 3"
    qtbot.waitUntil(lambda: _value(window, "Lens") != "…", timeout=5000)
    assert _value(window, "Lens") == "LAICA 50mm F1.8"
    assert window.sidebar.view_label.text() == "Gallery · 3 shown"
    window.gallery.list.select_row(2)
    assert _value(window, "File") == "C.JPG"
    qtbot.waitUntil(lambda: _value(window, "ISO") == "ISO 1600", timeout=5000)


def test_photo_info_in_large_view(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    _open_loupe(qtbot, window, tmp_path)
    assert _value(window, "File") == "A.JPG"
    assert window.sidebar.view_label.text() == "Large view · Fit"
    assert window.sidebar.size_row.isHidden()  # thumbnail size only in the gallery
    qtbot.waitUntil(lambda: _value(window, "Lens") != "…", timeout=5000)
    assert _value(window, "Camera") == "LAICA Test Synthetic One"
    assert _value(window, "Shutter") == "1/250 s"
    assert _value(window, "Aperture") == "f/2.8"
    assert _value(window, "ISO") == "ISO 400"
    assert _value(window, "Focal length") == "50 mm"
    assert _value(window, "Exposure") == "+0.7 EV"
    window.resize(400, 300)  # the 640 px fixture fits below 200 %
    QApplication.processEvents()
    window.loupe.set_scale(2.0)
    assert window.loupe.state.scale == 2.0
    assert window.sidebar.view_label.text() == "Large view · 200%"


def test_follows_navigation_and_decisions(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    _open_loupe(qtbot, window, tmp_path)
    window.store.set_setting("auto_advance", "false")
    press(qtbot, window, Qt.Key.Key_Right)
    qtbot.waitUntil(lambda: _value(window, "Lens") != "…", timeout=5000)
    assert _value(window, "File") == "B.JPG" and _value(window, "Position") == "2 of 3"
    assert _value(window, "Lens") == "—" and _value(window, "ISO") == "—"
    press(qtbot, window, Qt.Key.Key_P)
    press(qtbot, window, Qt.Key.Key_3)
    assert window.model.item(window.loupe.key).mark is Mark.KEEP
    assert _value(window, "Mark") == "Keep"
    assert _value(window, "Rating") == "★★★☆☆"
    assert window.sidebar.count_labels["Rated"].text() == "1"


def test_gallery_is_centred(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, _folder(tmp_path))
    window.resize(1100, 700)
    window.show()
    qtbot.waitExposed(window)
    lst = window.gallery.list
    window.gallery.set_thumb_size(160)
    lst.doItemsLayout()
    QApplication.processEvents()
    grid, cell = lst.gridSize(), lst.delegate.cell_size()
    columns = (lst.width() - 2 * lst.frameWidth()) // grid.width()
    assert grid.width() >= cell.width()
    # The painted thumbnail cells leave the same margin left of the first and right of the last column.
    first = lst.delegate.content_rect(QRect(0, 0, grid.width(), grid.height()))
    last = lst.delegate.content_rect(QRect((columns - 1) * grid.width(), 0, grid.width(), grid.height()))
    used = columns * grid.width()
    assert abs(first.left() - (used - last.right() - 1)) <= 1
