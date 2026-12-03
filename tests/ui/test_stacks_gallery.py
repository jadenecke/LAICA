"""Stacks in the gallery (feature 004 US2, T030): collapsed tiles, opening, decisions, edits."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.models import Mark, StackKind, StackOrigin
from laica.ui.gallery_model import StackInfo, StackRole
from laica.ui.main_window import GALLERY_PAGE, MainWindow
from tests.helpers.makernotes import SHORT, fuji, fuji_series
from tests.ui.conftest import open_and_wait, press

SHIFT = Qt.KeyboardModifier.ShiftModifier
MOD = Qt.KeyboardModifier.ControlModifier
T0 = datetime(2026, 11, 30, 22, 59, 9)
BRACKET = ("dscf0010", "dscf0011", "dscf0012")


def stacks_folder(tmp_path: Path) -> Path:
    """Two singles, an ISO bracket of three (camera-marked), a single, a multiple exposure."""
    shots = [
        ("DSCF0001", T0 - timedelta(seconds=30), fuji(), None),
        ("DSCF0002", T0 - timedelta(seconds=20), fuji(), None),
        *[(f"DSCF{10 + i:04d}", T0 + timedelta(seconds=0.2 * i), fuji(auto_bracketing=1, sequence=i + 1, drive=0),
           {0x8827: (SHORT, (iso,))}) for i, iso in enumerate((2500, 5000, 1250))],
        ("DSCF0020", T0 + timedelta(seconds=40), fuji(), None),
        *[(f"DSCF{30 + i:04d}", T0 + timedelta(seconds=60 + 5 * i), fuji(), None) for i in range(4)],
        ("DSCF0034", T0 + timedelta(seconds=82), fuji(exposure_count=4, composite=1024, composite_count=4,
                                                      multiple_exposure=3), None),
    ]
    return fuji_series(tmp_path / "stacks", shots)


def shown(window: MainWindow) -> list[str]:
    return window.proxy.visible_keys()


def info(window: MainWindow, key: str) -> StackInfo:
    row = window.proxy.row_of(key)
    assert row is not None, key
    value = window.proxy.index(row, 0).data(StackRole)
    assert isinstance(value, StackInfo)
    return value


def select(window: MainWindow, key: str) -> None:
    row = window.proxy.row_of(key)
    assert row is not None, key
    window.gallery.list.select_row(row)
    QApplication.processEvents()


def opened(qtbot, tmp_path: Path, window: MainWindow) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, stacks_folder(tmp_path))
    qtbot.waitUntil(lambda: len(window.stacks) == 2, timeout=5000)


def test_closed_stacks_are_one_tile_each(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    opened(qtbot, tmp_path, window)
    assert shown(window) == ["dscf0001", "dscf0002", "dscf0010", "dscf0020", "dscf0034"]
    iso, multi = window.stacks
    assert iso.kind is StackKind.ISO_BRACKET and iso.members == BRACKET and iso.cover == "dscf0010"
    assert multi.kind is StackKind.COMPOSITE and multi.cover == "dscf0034" and len(multi.members) == 5
    assert all(st.origin is StackOrigin.CAMERA for st in window.stacks)
    i = info(window, "dscf0010")
    assert i.is_cover and not i.open and i.size == 3 and i.unmarked == 3
    window.gallery.list.viewport().repaint()
    assert window.gallery.delegate.stack_tiles.get("dscf0010") == "closed"


def test_open_close_with_e_enter_escape(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    opened(qtbot, tmp_path, window)
    select(window, "dscf0010")
    press(qtbot, window, Qt.Key.Key_E)
    assert shown(window)[2:5] == list(BRACKET)
    assert window.gallery.list.current_key() == "dscf0010"
    press(qtbot, window, Qt.Key.Key_E)
    assert "dscf0011" not in shown(window)
    press(qtbot, window, Qt.Key.Key_Return)  # Enter on a closed stack opens it, not the large view
    assert "dscf0011" in shown(window) and window.stack.currentIndex() == GALLERY_PAGE
    press(qtbot, window, Qt.Key.Key_Escape)  # no filter: Escape closes the open stack
    assert "dscf0011" not in shown(window)


def test_decisions_on_a_closed_stack_apply_to_all_frames(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    opened(qtbot, tmp_path, window)
    select(window, "dscf0010")
    press(qtbot, window, Qt.Key.Key_X)
    assert [window.model.item(k).mark for k in BRACKET] == [Mark.REJECT] * 3  # type: ignore[union-attr]
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    assert [window.model.item(k).mark for k in BRACKET] == [Mark.NONE] * 3  # type: ignore[union-attr]
    # Inside an open stack a key applies to the selected frame only.
    select(window, "dscf0010")
    press(qtbot, window, Qt.Key.Key_E)
    select(window, "dscf0011")
    press(qtbot, window, Qt.Key.Key_X)
    marks = [window.model.item(k).mark for k in BRACKET]  # type: ignore[union-attr]
    assert marks == [Mark.NONE, Mark.REJECT, Mark.NONE]
    press(qtbot, window, Qt.Key.Key_E)
    i = info(window, "dscf0010")
    assert (i.kept, i.rejected, i.unmarked) == (0, 1, 2)


def test_cover_take_out_make_and_dissolve(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    opened(qtbot, tmp_path, window)
    select(window, "dscf0010")
    press(qtbot, window, Qt.Key.Key_E)
    select(window, "dscf0012")
    press(qtbot, window, Qt.Key.Key_E, SHIFT)  # Shift+E: this frame becomes the cover
    assert window.model.stack_of("dscf0012").cover == "dscf0012"  # type: ignore[union-attr]
    press(qtbot, window, Qt.Key.Key_O, SHIFT)  # Shift+O: take it out
    st = window.model.stack_of("dscf0010")
    assert st is not None and st.members == ("dscf0010", "dscf0011") and st.origin is StackOrigin.USER
    assert window.model.stack_of("dscf0012") is None
    press(qtbot, window, Qt.Key.Key_Z, MOD)
    assert window.model.stack_of("dscf0012") is not None
    # T: stack two singles; Shift+U dissolves it again.
    select(window, "dscf0001")
    window.gallery.list.select_row(window.proxy.row_of("dscf0002"), extend=True)  # type: ignore[arg-type]
    press(qtbot, window, Qt.Key.Key_T)
    made = window.model.stack_of("dscf0001")
    assert made is not None and made.members == ("dscf0001", "dscf0002") and made.origin is StackOrigin.USER
    select(window, made.cover)
    press(qtbot, window, Qt.Key.Key_U, SHIFT)
    assert window.model.stack_of("dscf0001") is None
    assert frozenset({"dscf0001", "dscf0002"}) in window.dismissed


def test_stacks_survive_reopening(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    opened(qtbot, tmp_path, window)
    select(window, "dscf0034")
    press(qtbot, window, Qt.Key.Key_U, SHIFT)  # dissolve the multiple exposure
    assert len(window.stacks) == 1
    folder = window.session.folder_path  # type: ignore[union-attr]
    window.open_folder(folder.parent)
    qtbot.waitUntil(lambda: window.session is not None and window.session.folder_path == folder.parent,
                    timeout=10000)
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.grouping_settled, timeout=10000)
    assert [st.members for st in window.stacks] == [BRACKET]  # dissolved stays dissolved (FR-017)


def test_hand_held_panorama_is_suggested_and_confirmed(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    """US3 through the window: shifts measured in the decode pool, a suggested panorama stack."""
    from tests.helpers import scenes

    frames = scenes.pan(6, step=60, seed=4, size=(240, 160))
    folder = tmp_path / "pano"
    for i, img in enumerate(frames):
        fuji_series(folder, [(f"DSCF{100 + i:04d}", T0 + timedelta(seconds=0.5 * i),
                              fuji(auto_bracketing=1, sequence=i + 1, drive=0x05010301), None)], image=img)
    open_and_wait(qtbot, window, folder)
    qtbot.waitUntil(lambda: len(window.stacks) == 1, timeout=20000)
    (st,) = window.stacks
    assert st.kind is StackKind.PANORAMA and st.origin is StackOrigin.SUGGESTED and len(st.members) == 6
    select(window, st.cover)
    assert window.model.type_of(st.cover).label == "PANO"
    press(qtbot, window, Qt.Key.Key_K, SHIFT)
    assert window.stacks[0].origin is StackOrigin.CONFIRMED
