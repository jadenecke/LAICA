"""Feature 017: rotate and crop (specs/017-crop-rotate-export, US1 / US2)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.models import CropRect, PhotoEdit
from laica.ui.main_window import MainWindow
from tests.ui.conftest import open_and_wait, press

MOD_ALT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
MOD = Qt.KeyboardModifier.ControlModifier


def _hashes(folder: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir()) if p.is_file()}


def _open(qtbot, window: MainWindow, folder: Path) -> list[str]:  # noqa: ANN001
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.metadata_settled, timeout=20000)
    window.gallery.list.setFocus()
    window.gallery.list.select_row(0)
    return [window.proxy.key_at(r) or "" for r in range(window.proxy.rowCount())]


def test_rotate_turns_the_tile_persists_and_undoes(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    before = _hashes(sample_folder)
    keys = _open(qtbot, window, sample_folder)
    first = window.model.item(keys[0])
    assert first is not None and first.full_width and first.full_height
    landscape = window.gallery.delegate.image_width(first)
    press(qtbot, window, Qt.Key.Key_Right, MOD_ALT)
    assert first.edit == PhotoEdit(1)
    assert window.gallery.delegate.image_width(first) < landscape  # now portrait
    qtbot.waitUntil(lambda: window.store.load_edits(sample_folder) == {keys[0]: PhotoEdit(1)}, timeout=5000)
    press(qtbot, window, Qt.Key.Key_Left, MOD_ALT)
    press(qtbot, window, Qt.Key.Key_Left, MOD_ALT)
    assert first.edit == PhotoEdit(3)
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    assert first.edit == PhotoEdit(0)
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    assert first.edit == PhotoEdit(1)
    qtbot.waitUntil(lambda: window.store.load_edits(sample_folder) == {keys[0]: PhotoEdit(1)}, timeout=5000)
    open_and_wait(qtbot, window, sample_folder)  # reopened: still turned
    again = window.model.item(keys[0])
    assert again is not None and again.edit == PhotoEdit(1)
    assert _hashes(sample_folder) == before  # the files are never touched


def test_rotate_several_photos_is_one_undo_step(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    window.gallery.list.select_row(0)
    window.gallery.list.select_row(2, extend=True)
    targets = window.gallery.list.selected_keys()
    assert len(targets) >= 2
    press(qtbot, window, Qt.Key.Key_Right, MOD_ALT)
    assert all(window.model.item(k).edit.turns == 1 for k in targets)  # type: ignore[union-attr]
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    assert all(window.model.item(k).edit.is_none for k in targets)  # type: ignore[union-attr]
    assert keys


def test_large_view_shows_the_edited_shape_and_maps_faces(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    press(qtbot, window, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: window.loupe.key == keys[0], timeout=5000)
    it = window.model.item(keys[0])
    assert it is not None and it.full_width and it.full_height
    w, h = window.loupe.full_size()
    assert (w, h) == (it.full_width, it.full_height)
    press(qtbot, window, Qt.Key.Key_Right, MOD_ALT)
    assert window.loupe.full_size() == (h, w)
    # A face at the top-left of the upright photo is at the top-right after a clockwise turn.
    window.loupe.show_faces = True
    window.loupe.faces_for = lambda _k: [(1, (0.0, 0.0, 0.2, 0.1), "A", "NAMED")]
    window.loupe.repaint()
    rect = window.loupe.image_rect()
    face = window.loupe.face_rects[1]
    assert abs(face.right() - rect.right()) < 2 and abs(face.top() - rect.top()) < 2
    # Cropped to the right half of the turned photo: the face is still there, at the crop's top-right.
    window.apply_edit({keys[0]: PhotoEdit(1, CropRect(0.5, 0.0, 0.5, 1.0))}, "Crop")
    assert window.loupe.full_size()[0] == round(h / 2) or abs(window.loupe.full_size()[0] - h / 2) <= 1
    window.loupe.repaint()
    rect = window.loupe.image_rect()
    face = window.loupe.face_rects[1]
    assert abs(face.right() - rect.right()) < 2


def _crop_open(qtbot, window: MainWindow, sample_folder: Path) -> tuple[list[str], object]:  # noqa: ANN001
    keys = _open(qtbot, window, sample_folder)
    press(qtbot, window, Qt.Key.Key_R)  # from the gallery: opens the large view and the tool
    qtbot.waitUntil(lambda: window.loupe.crop is not None, timeout=5000)
    return keys, window.loupe.crop


def test_crop_tool_keys_apply_cancel_reset_and_undo(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys, _crop = _crop_open(qtbot, window, sample_folder)
    assert window.active_contexts() == ["K"]
    it = window.model.item(keys[0])
    assert it is not None and it.full_width and it.full_height
    whole = window.loupe.full_size()
    press(qtbot, window, Qt.Key.Key_A)  # free → 1:1
    crop = window.loupe.crop
    assert crop is not None and crop.aspect_name == "1:1"
    x, y, w, h = crop.box
    assert abs(w * crop.width - h * crop.height) <= 1
    press(qtbot, window, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)  # moved 10 % (clamped)
    press(qtbot, window, Qt.Key.Key_Return)
    assert window.loupe.crop is None and it.edit.crop is not None
    w_px, h_px = window.loupe.full_size()
    assert abs(w_px - h_px) <= 1 and w_px < whole[0]
    # Escape leaves without changes.
    press(qtbot, window, Qt.Key.Key_R)
    press(qtbot, window, Qt.Key.Key_Backspace)
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.loupe.crop is None and it.edit.crop is not None
    # Reset + Enter removes the crop; undo brings it back.
    press(qtbot, window, Qt.Key.Key_R)
    press(qtbot, window, Qt.Key.Key_Backspace)
    press(qtbot, window, Qt.Key.Key_Return)
    assert it.edit.crop is None and window.loupe.full_size() == whole
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    assert it.edit.crop is not None


def test_crop_by_mouse_and_turning_while_cropping(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    keys, _crop = _crop_open(qtbot, window, sample_folder)
    crop = window.loupe.crop
    assert crop is not None
    rect = window.loupe.image_rect()
    from PySide6.QtCore import QPointF

    # Draw a new frame over the left half (outside the current frame is impossible: it is whole,
    # so press near the middle-left corner region of a reset frame).
    crop.box = (0.5, 0.5, 0.5, 0.5)
    crop.press(QPointF(rect.x() + rect.width() * 0.1, rect.y() + rect.height() * 0.1), rect)
    assert crop.drag == "new"
    crop.drag_to(QPointF(rect.x() + rect.width() * 0.4, rect.y() + rect.height() * 0.6), rect)
    crop.release()
    x, y, w, h = crop.box
    assert abs(x - 0.1) < 0.01 and abs(w - 0.3) < 0.01 and abs(h - 0.5) < 0.01
    press(qtbot, window, Qt.Key.Key_Right, MOD_ALT)  # turn while cropping: the frame turns along
    it = window.model.item(keys[0])
    assert it is not None and it.edit.turns == 1 and crop.turns == 1
    x2, y2, w2, h2 = crop.box
    assert abs(w2 - 0.5) < 0.01 and abs(h2 - 0.3) < 0.01
    press(qtbot, window, Qt.Key.Key_Return)
    assert it.edit.turns == 1 and it.edit.crop is not None and abs(it.edit.crop.w - 0.5) < 0.01


def test_minimum_crop_size(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    _keys, _crop = _crop_open(qtbot, window, sample_folder)
    crop = window.loupe.crop
    assert crop is not None
    crop.set_box((0.5, 0.5, 0.0001, 0.0001))
    x, y, w, h = crop.box
    assert w * crop.width >= 31.99 or w * crop.width >= crop.width - 0.01
    assert h * crop.height >= 31.99 or h * crop.height >= crop.height - 0.01
