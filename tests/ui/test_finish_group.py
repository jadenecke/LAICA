"""Finish one group (feature 009, T019, spec US2, contracts/finish-overview.md)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer

from laica.core.history import mark_change
from laica.core.models import Mark
from laica.ui.finish_dialog import FinishDialog
from laica.ui.main_window import MainWindow
from tests.helpers.trash import RecordingTrash
from tests.ui.conftest import press
from tests.ui.test_groups import grouped  # noqa: F401 - fixture

MOD_SHIFT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
SERIES_1 = ["a_0000", "a_0001", "a_0002", "a_0003", "a_0004"]
SERIES_2 = ["b_0000", "b_0001", "b_0002", "b_0003"]


def _mark(window: MainWindow, keys: list[str], mark: Mark) -> None:
    assert window.session is not None and window.history is not None
    window.history.apply(mark_change(window.session, keys, mark))


def _select(window: MainWindow, key: str) -> None:
    row = window.proxy.row_of(key)
    assert row is not None
    window.gallery.list.select_row(row)
    window.gallery.list.setFocus()


def _finish_group(qtbot, window: MainWindow, out: Path, confirm: bool = True) -> list[FinishDialog]:  # noqa: ANN001
    """Press Mod+Shift+Enter; the modal overview is driven from inside its event loop."""
    seen: list[FinishDialog] = []

    def drive() -> None:
        d = window._finish_dialog  # noqa: SLF001
        assert isinstance(d, FinishDialog)
        seen.append(d)
        d.set_target(out)
        if not confirm:
            d.reject()
            return
        d.confirm_box.setChecked(True)
        d.confirm()
        qtbot.waitUntil(lambda: d.phase == "done", timeout=10000)
        d.accept()

    QTimer.singleShot(100, drive)
    press(qtbot, window, Qt.Key.Key_Return, MOD_SHIFT)
    return seen


def test_only_the_groups_photos_are_handled(qtbot, grouped: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001, F811
    _mark(grouped, SERIES_1[:3], Mark.KEEP)
    _mark(grouped, SERIES_1[3:], Mark.REJECT)
    _mark(grouped, ["b_0000"], Mark.KEEP)  # another group: decided only partly, untouched
    trash = RecordingTrash()
    grouped.trash_factory = lambda: trash
    _select(grouped, "a_0001")
    out = tmp_path / "out"
    seen = _finish_group(qtbot, grouped, out)
    d = seen[0]
    assert d.windowTitle().startswith("Finish group")
    assert d.plan is not None and d.plan.unmarked_keys == () and d.stay_label.isHidden()
    exported = sorted(p.name.split("_", 2)[2] for p in out.rglob("*") if p.is_file())
    assert exported == ["a_0000.JPG", "a_0001.JPG", "a_0002.JPG"]
    assert sorted(p.name for p in trash.trashed) == ["a_0003.JPG", "a_0004.JPG"]
    source = grouped.session.folder_path
    assert all((source / f"{k}.DNG").exists() for k in SERIES_2)  # the other group stays
    # The recording trash removes nothing, so only the exported photos leave the gallery here.
    qtbot.waitUntil(lambda: not set(SERIES_1[:3]) & set(grouped.model.keys()), timeout=10000)
    assert grouped.gallery.list.current_key() == "b_0000"  # on to the next group


def test_undecided_group_does_not_open(qtbot, grouped: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001, F811
    _mark(grouped, SERIES_1[:4], Mark.KEEP)
    _select(grouped, "a_0000")
    opened: list[object] = []
    QTimer.singleShot(100, lambda: opened.append(grouped._finish_dialog))  # noqa: SLF001
    press(qtbot, grouped, Qt.Key.Key_Return, MOD_SHIFT)
    qtbot.wait(150)
    assert opened == [None]
    assert "1 photo of this group is still undecided" in grouped.statusBar().currentMessage()
    assert grouped.gallery.list.current_key() == "a_0004"


def test_taking_a_photo_out_blocks_the_group_finish(qtbot, grouped: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001, F811
    _mark(grouped, ["s_0000"], Mark.REJECT)
    _select(grouped, "s_0000")
    scope = grouped.group_finish_scope(grouped.grouping.group_of("s_0000").id)
    grouped.trash_factory = RecordingTrash
    d = grouped.finish_dialog(scope, focus="trash", title="Finish group")
    assert isinstance(d, FinishDialog) and d.plan is not None and d.plan.removal is not None
    d.removal_panel.take_out("s_0000")
    assert d.undecided == 1 and "now undecided" in d.stay_label.text()
    d.confirm_box.setChecked(True)
    assert not d.finish_button.isEnabled()
    d.reject()


def test_a_second_group_adds_to_the_same_export_folder(qtbot, grouped: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001, F811
    _mark(grouped, SERIES_1, Mark.KEEP)
    _mark(grouped, SERIES_2, Mark.KEEP)
    grouped.trash_factory = RecordingTrash
    out = tmp_path / "out"
    _select(grouped, "a_0000")
    _finish_group(qtbot, grouped, out)
    qtbot.waitUntil(lambda: "a_0000" not in set(grouped.model.keys()), timeout=10000)
    _select(grouped, "b_0000")
    _finish_group(qtbot, grouped, out)
    numbers = sorted(int(p.name.split("_")[1]) for p in out.rglob("*") if p.is_file() and p.suffix == ".JPG")
    assert numbers == list(range(1, 10))  # one running number, no clash across the two finishes


def test_closed_stack_frames_count(qtbot, grouped: MainWindow) -> None:  # noqa: F811
    from laica.core.models import Stack, StackKind, StackOrigin

    st = Stack("s1", str(grouped.session.folder_path), StackKind.EXPOSURE_BRACKET, ("s_0000", "d_0000"), "s_0000",
               StackOrigin.USER)
    grouped.stacks = [st]
    scope = grouped.group_finish_scope(grouped.grouping.group_of("s_0000").id)
    assert {"s_0000", "d_0000"} <= scope.keys
