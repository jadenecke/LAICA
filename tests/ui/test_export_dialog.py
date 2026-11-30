"""Export overview and summary (feature 003 US4, T042, contracts/export-layout.md)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QAbstractItemView, QApplication

from laica.core.history import mark_change
from laica.core.models import Mark
from laica.ui.export_dialog import ExportDialog
from laica.ui.main_window import MainWindow
from tests.helpers.files import hash_tree
from tests.ui.conftest import send_key
from tests.ui.test_groups import grouped  # noqa: F401 - fixture

MOD = Qt.KeyboardModifier.ControlModifier


def _keep(window: MainWindow, keys: list[str], mark: Mark = Mark.KEEP) -> None:
    assert window.session is not None and window.history is not None
    window.history.apply(mark_change(window.session, keys, mark))


@pytest.fixture
def culled(grouped: MainWindow) -> MainWindow:  # noqa: F811
    """Burst a: two kept, one rejected; burst b: one kept; the single kept; day 2 untouched."""
    _keep(grouped, ["a_0000", "a_0002", "b_0001", "s_0000"])
    _keep(grouped, ["a_0001"], Mark.REJECT)
    return grouped


def _dialog(window: MainWindow, target: Path) -> ExportDialog:
    d = window.export_dialog()
    assert d is not None
    d.set_target(target)
    d.show()
    QApplication.processEvents()
    return d


def _rows(d: ExportDialog) -> dict[str, tuple[str, str]]:
    return {d.tree.topLevelItem(i).text(0): (d.tree.topLevelItem(i).text(1), d.tree.topLevelItem(i).text(3))
            for i in range(d.tree.topLevelItemCount())}


def test_overview_lists_folders_counts_and_warns(qtbot, culled: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    opened: list[object] = []

    def close() -> None:  # Mod+E runs the dialog modally: close it from inside its event loop
        opened.append(culled._export_dialog)
        culled._export_dialog.reject()  # type: ignore[union-attr]

    QTimer.singleShot(50, close)
    send_key(qtbot, culled, Qt.Key.Key_E, MOD)
    assert isinstance(opened[0], ExportDialog)
    d = _dialog(culled, tmp_path / "out")
    rows = _rows(d)
    assert set(rows) == {"2026-06-01 09-00 Series 1", "2026-06-01 09-00 Series 2", "Singles"}
    assert rows["2026-06-01 09-00 Series 1"][0] == "2"
    assert "8 photos are still unmarked" in d.unmarked_label.text()
    assert d.show_unmarked_button.isVisible()
    assert not d.move_button.isEnabled()
    d.confirm_box.setChecked(True)
    assert d.move_button.isEnabled()
    assert "4 photos" in d.confirm_box.text()
    d.reject()


def test_show_unmarked_closes_and_filters(qtbot, culled: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    d = _dialog(culled, tmp_path / "out")
    send_key(qtbot, d, Qt.Key.Key_U, MOD)
    assert not d.isVisible()
    assert culled.proxy.mark_filter is Mark.NONE
    assert culled.proxy.rowCount() == 8


def test_f2_renames_a_folder_and_the_group(qtbot, culled: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    d = _dialog(culled, tmp_path / "out")
    item = next(d.tree.topLevelItem(i) for i in range(d.tree.topLevelItemCount())
                if d.tree.topLevelItem(i).text(0).endswith("Series 1"))
    d.tree.setCurrentItem(item)
    d.tree.setFocus()
    send_key(qtbot, d, Qt.Key.Key_F2)
    assert d.tree.state() == QAbstractItemView.State.EditingState
    send_key(qtbot, d, Qt.Key.Key_Escape)  # the editor takes Esc (cancels the edit), not the dialog
    assert d.isVisible() and d.tree.state() != QAbstractItemView.State.EditingState
    item.setText(0, "Heron take-off")  # as if typed and confirmed with Enter
    qtbot.waitUntil(lambda: "Heron take-off" in _rows(d), timeout=2000)
    g = culled.grouping.group_of("a_0000")
    assert g.name == "Heron take-off"
    assert culled.history.can_undo  # the rename is an ordinary, undoable grouping change
    d.reject()


def test_confirmed_export_moves_and_records(qtbot, culled: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    source = culled.session.folder_path
    before = hash_tree(source)
    out = tmp_path / "out"
    d = _dialog(culled, out)
    send_key(qtbot, d, Qt.Key.Key_Return, MOD)  # not ticked: nothing happens
    assert d.phase == "overview" and not out.exists()
    d.confirm_box.setChecked(True)
    send_key(qtbot, d, Qt.Key.Key_Return, MOD)
    qtbot.waitUntil(lambda: d.phase == "done", timeout=10000)
    after = hash_tree(out)
    assert after["2026-06-01 09-00 Series 1/a_0000.JPG"] == before["a_0000.JPG"]
    assert after["2026-06-01 09-00 Series 2/b_0001.DNG"] == before["b_0001.DNG"]  # RAW of the pair too
    assert after["Singles/s_0000.JPG"] == before["s_0000.JPG"]
    assert len(after) == 5
    assert "cannot move" in d.summary_label.text().lower() or "can't move" in d.summary_label.text().lower()
    assert d.reveal_button.isVisible()
    d.accept()
    moved = {"a_0000", "a_0002", "b_0001", "s_0000"}
    qtbot.waitUntil(lambda: not moved & set(culled.model.keys()), timeout=10000)
    assert {row[0] for row in culled.store.export_log(source)} == moved
    assert (source / "a_0001.JPG").exists()  # rejected photos stay
    assert culled.store.get_setting("export.last_target_parent") == str(tmp_path)


def test_target_inside_source_is_refused(culled: MainWindow) -> None:
    d = _dialog(culled, culled.session.folder_path / "export")
    d.confirm_box.setChecked(True)
    assert not d.move_button.isEnabled()
    assert "inside" in d.problem_label.text()
    d.reject()


def test_default_target(culled: MainWindow) -> None:
    d = culled.export_dialog()
    assert d is not None
    src = culled.session.folder_path
    assert d.target == src.parent / f"{src.name} — export"
    d.reject()
