"""The information sidebar (folder, progress, filter, photo info, view) and the centred gallery."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QApplication, QLabel, QStyle

from laica.core.models import Mark
from laica.ui.main_window import MainWindow
from laica.ui.shortcuts import ActionRegistry
from tests.helpers.raw_fixtures import EXPOSURE, ExifInfo, write_jpeg
from tests.ui.conftest import open_and_wait, press

MOD_SHIFT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier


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


def test_folder_and_progress_in_the_status_bar(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    st = window.status
    assert st.folder_name.full_text() == "No folder open" and st.folder_item.isHidden()
    folder = _folder(tmp_path)
    open_and_wait(qtbot, window, folder)
    assert st.folder_name.full_text() == "shoot" and "shoot" in st.folder_item.text()
    assert st.folder_path == str(folder.resolve()) and st.folder_count == 3
    window.gallery.list.select_row(0)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_P)
    assert st.count_labels["Kept"].text() == "1" and st.progress.value() == 1 and st.progress.maximum() == 3
    assert st.progress_text.text() == "1 of 3 decided"
    label = st._counts_label().text()  # noqa: SLF001  # symbols and numbers only
    assert "✓</span> 1" in label and "Kept" not in label
    press(qtbot, window, Qt.Key.Key_I, MOD_SHIFT)  # the detail box names them
    assert st.popup is not None and st.popup.isVisible() and st.popup.property("kind") == "progress"
    texts = [w.text() for w in st.popup.findChildren(QLabel)]
    assert any("Kept" in t for t in texts) and any("1 of 3 decided" in t for t in texts)
    st.popup.close()
    st.show_folder()
    assert any(str(folder.resolve()) in w.text() for w in st.popup.findChildren(QLabel))
    st.popup.close()
    assert "Folder" not in window.sidebar.sections and "Progress" not in window.sidebar.sections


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
    assert window.status.count_labels["Rated"].text() == "1"


def test_gallery_columns_fill_the_width_at_every_size(qtbot, tmp_path: Path, window: MainWindow) -> None:  # noqa: ANN001
    folder = tmp_path / "many"
    folder.mkdir()
    for i in range(40):
        write_jpeg(folder / f"I{i:03d}.JPG", 64, 48)
    open_and_wait(qtbot, window, folder)
    window.resize(1300, 820)
    window.show()
    qtbot.waitExposed(window)
    lst, delegate = window.gallery.list, window.gallery.delegate
    for size in range(96, 520, 9):
        window.gallery.zoom_by(size / window.gallery.thumb_size)  # as a pinch does
        window.gallery.flush_zoom()
        qtbot.wait(150)  # Qt's delayed relayout
        vw, cell = lst.viewport().width(), delegate.cell_size().width()
        if not lst.verticalScrollBar().isVisible():  # Qt keeps room for the scroll bar
            vw -= lst.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, lst)
        rects = [lst.visualRect(lst.model().index(r, 0)) for r in range(lst.model().rowCount())]
        first_row = [r for r in rects if r.y() == rects[0].y()]
        from laica.ui.gallery_view import GROUP_HGAP

        reserve = GROUP_HGAP if lst.group_flow else 0  # with group bands a row keeps room for one gap
        expected = max(1, (vw - 1 - reserve) // cell)
        assert len(first_row) == expected, f"size {window.gallery.thumb_size}"
        # Even margins: the space left of the first and right of the last thumbnail match.
        left, right = first_row[0].left(), vw - 1 - first_row[-1].right()
        assert abs(left - right) <= expected + 1, f"size {window.gallery.thumb_size}: {left} vs {right}"
    _ = QRect, QApplication
