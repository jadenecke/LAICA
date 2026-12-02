"""Image types in the gallery and the sidebar (feature 004 US1, T018)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtWidgets import QApplication

from laica.ui.gallery_model import TypeRole
from laica.ui.main_window import MainWindow
from tests.helpers.makernotes import fuji, fuji_series
from tests.ui.conftest import open_and_wait

T0 = datetime(2026, 11, 30, 22, 57, 43)


def types_folder(tmp_path: Path) -> Path:
    return fuji_series(tmp_path / "types", [
        ("DSCF0001", T0, fuji(picture_mode=0x300), None),
        ("DSCF0002", T0 + timedelta(seconds=10), fuji(picture_mode=0x30, composite=128, composite_count=3), None),
        ("DSCF0003", T0 + timedelta(seconds=20), fuji(auto_bracketing=1, sequence=1, drive=0x0F010302), None),
        ("DSCF0004", T0 + timedelta(seconds=40), fuji(picture_mode=0x16, composite=32, composite_count=20,
                                                      panorama_angle=120, panorama_direction=4), None),
    ])


def _paint(window: MainWindow) -> None:
    window.gallery.list.viewport().repaint()
    QApplication.processEvents()


def test_types_and_badges(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, types_folder(tmp_path))
    labels = {window.proxy.index(r, 0).data(TypeRole).description: window.proxy.key_at(r)
              for r in range(window.proxy.rowCount())}
    assert set(labels) == {"Plain photo", "In-camera HDR · 3 frames", "Panorama · 20 frames"}
    _paint(window)
    rects = window.gallery.delegate.type_badge_rects
    assert set(rects) == {"dscf0002", "dscf0004"}  # plain photos and bursts carry no badge


def test_sidebar_type_section(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, types_folder(tmp_path))
    window.gallery.list.select_row(window.proxy.row_of("dscf0002"))
    window.update_photo_info()
    sb = window.sidebar
    assert sb.type_title.full_text() == "In-camera HDR · 3 frames"
    assert sb.type_origin.text() == "From the camera's markings"
    assert "CompositeImageMode" in sb.type_evidence.text()
    window.gallery.list.select_row(window.proxy.row_of("dscf0003"))
    window.update_photo_info()
    assert sb.type_title.full_text() == "Plain photo"
    assert "burst" in sb.type_evidence.text()


def test_badges_toggle_is_remembered(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, types_folder(tmp_path))
    assert window.registry.trigger("view.type_badges")
    assert window.store.get_bool("view.type_badges") is False
    _paint(window)
    assert window.gallery.delegate.type_badge_rects == {}
    assert window.registry.trigger("view.type_badges")
    assert window.store.get_bool("view.type_badges") is True
    _paint(window)
    assert window.gallery.delegate.type_badge_rects
