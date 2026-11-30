"""Quality-of-life actions (feature 002 US3, US5–US7)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core.models import Mark
from laica.ui.main_window import LOUPE_PAGE, MainWindow
from tests.ui.conftest import open_and_wait, press

SHIFT = Qt.KeyboardModifier.ShiftModifier


def _mark(window: MainWindow, rows: list[int], mark: Mark) -> None:
    from laica.core.history import mark_change

    assert window.session is not None and window.history is not None
    keys = [window.proxy.key_at(r) for r in rows]
    window.history.apply(mark_change(window.session, [k for k in keys if k], mark))


# -- US3: next / previous unmarked (T031) -------------------------------------------------


def test_next_unmarked_in_gallery(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    n = window.proxy.rowCount()
    _mark(window, [r for r in range(n) if r not in (2, 5)], Mark.KEEP)
    lst = window.gallery.list
    lst.select_row(0)
    press(qtbot, window, Qt.Key.Key_N)
    assert lst.currentIndex().row() == 2
    press(qtbot, window, Qt.Key.Key_N)
    assert lst.currentIndex().row() == 5
    press(qtbot, window, Qt.Key.Key_N)
    assert lst.currentIndex().row() == 2  # wraps
    press(qtbot, window, Qt.Key.Key_N, SHIFT)
    assert lst.currentIndex().row() == 5


def test_next_unmarked_in_large_view_keeps_zoom(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    n = window.proxy.rowCount()
    _mark(window, [r for r in range(n) if r != 4], Mark.REJECT)
    window.gallery.list.select_row(0)
    window.open_loupe()
    assert window.stack.currentIndex() == LOUPE_PAGE
    window.loupe.set_scale(1.0)
    scale = window.loupe.state.scale
    press(qtbot, window, Qt.Key.Key_N)
    assert window.loupe.key == window.proxy.key_at(4)
    assert window.loupe.state.scale == scale


def test_none_left_shows_message(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    n = window.proxy.rowCount()
    _mark(window, [0, 1], Mark.KEEP)
    window.set_mark_filter(Mark.KEEP)  # only kept photos are shown: none unmarked
    lst = window.gallery.list
    lst.select_row(1)
    press(qtbot, window, Qt.Key.Key_N)
    assert lst.currentIndex().row() == 1
    assert "No unmarked photos left" in window.statusBar().currentMessage()
    assert n > 2


# -- US5: recent folders (T045) -----------------------------------------------------------


def _small(tmp_path: Path, name: str) -> Path:
    from tests.tools.make_sample_folder import make_sample_folder

    return make_sample_folder(tmp_path / name, pairs=2, raw_only=0, jpeg_only=1, sidecars=0, size=(200, 133))


def _recent_texts(window: MainWindow) -> list[str]:
    window.recent_menu.aboutToShow.emit()
    return [a.text() for a in window.recent_menu.actions() if not a.isSeparator()]


def test_recent_menu_lists_and_opens(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folders = [_small(tmp_path, n) for n in ("alpha", "beta", "gamma")]
    for f in folders:
        open_and_wait(qtbot, window, f)
    texts = _recent_texts(window)
    assert texts[:3] == ["gamma", "beta", "alpha"]
    assert texts[-1] == "Clear list"
    alpha = next(a for a in window.recent_menu.actions() if a.text() == "alpha")
    alpha.trigger()
    qtbot.waitUntil(lambda: window.session is not None and window.session.folder_path == folders[0].resolve(),
                    timeout=10000)
    assert _recent_texts(window)[:3] == ["alpha", "gamma", "beta"]


def test_recent_missing_folder_offers_removal(qtbot, window: MainWindow, tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    a, b = _small(tmp_path, "alpha"), _small(tmp_path, "beta")
    open_and_wait(qtbot, window, a)
    open_and_wait(qtbot, window, b)
    a.rename(tmp_path / "alpha-moved")
    asked: list[str] = []
    monkeypatch.setattr(window, "ask_remove_recent", lambda path: asked.append(path) or True)
    window.open_recent(str(a.resolve()))
    qtbot.waitUntil(lambda: bool(asked), timeout=5000)
    assert _recent_texts(window)[0] == "beta" and "alpha" not in _recent_texts(window)
    assert window.session is not None and window.session.folder_path == b.resolve()


def test_clear_list(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, _small(tmp_path, "alpha"))
    window.recent_menu.aboutToShow.emit()
    next(a for a in window.recent_menu.actions() if a.text() == "Clear list").trigger()
    assert _recent_texts(window) == ["No recent folders", "Clear list"]


def test_mod_shift_o_pops_up_menu(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, _small(tmp_path, "alpha"))
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier | SHIFT)
    qtbot.waitUntil(window.recent_menu.isVisible, timeout=2000)
    window.recent_menu.close()


def test_reopen_last_folder(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    a = _small(tmp_path, "alpha")
    from laica.core.recent import RecentFolder, serialise

    window.store.set_setting("recent.folders", serialise([RecentFolder(str(a), "2026-11-30T12:00:00")]))
    window.reopen_last_folder()
    qtbot.waitUntil(lambda: window.session is not None and window.session.folder_path == a.resolve(),
                    timeout=10000)


def test_reopen_last_folder_missing(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    from laica.core.recent import RecentFolder, serialise

    gone = tmp_path / "gone"
    window.store.set_setting("recent.folders", serialise([RecentFolder(str(gone), "2026-11-30T12:00:00")]))
    window.reopen_last_folder()
    qtbot.waitUntil(lambda: "Last folder not available" in window.empty_label.text(), timeout=5000)
    assert str(gone) in window.empty_label.text()
    assert window.session is None


def test_settings_has_reopen_option(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    from laica.ui.settings_dialog import SettingsDialog

    d = SettingsDialog(window, window.store)
    assert not d.reopen_last.isChecked()
    d.reopen_last.setChecked(True)
    assert window.store.get_bool("startup.reopen_last")
    d.close()


# -- US6: full screen and hidden chrome (T051) --------------------------------------------


def test_fullscreen_toggle_restores_state(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    window.showMaximized()
    QApplication.processEvents()
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_F)
    assert window.isFullScreen()
    press(qtbot, window, Qt.Key.Key_F)
    assert not window.isFullScreen() and window.isMaximized()
    window.showNormal()
    QApplication.processEvents()
    window.registry.trigger("view.fullscreen")
    assert window.isFullScreen()
    window.registry.trigger("view.fullscreen")
    assert not window.isFullScreen() and not window.isMaximized()


def test_platform_fullscreen_chord(window: MainWindow) -> None:
    from laica.ui.shortcuts import IS_MAC, chord

    spec = "Meta+Mod+F" if IS_MAC else "F11"
    action = window.registry.binding("G", chord(spec))
    assert action is not None and action.id == "view.fullscreen"


def test_hide_chrome_with_tab(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    from laica.ui.shortcuts import IS_MAC

    open_and_wait(qtbot, window, sample_folder)
    window.store.set_setting("auto_advance", "false")
    lst = window.gallery.list
    lst.setFocus()
    press(qtbot, window, Qt.Key.Key_Tab)
    assert not window.statusBar().isVisible()
    assert window.menuBar().isVisible() is IS_MAC  # macOS keeps its global menu bar
    assert QApplication.focusWidget() is lst  # Tab did not move focus
    assert window.store.get_bool("view.chrome_hidden")
    press(qtbot, window, Qt.Key.Key_X)
    assert not window.toast.isVisible()  # the sidebar shows the counts
    press(qtbot, window, Qt.Key.Key_I)  # hide the sidebar too: decisions are confirmed by a toast
    press(qtbot, window, Qt.Key.Key_Right)
    press(qtbot, window, Qt.Key.Key_X)
    assert window.toast.isVisible() and "Rejected" in window.toast.text()
    press(qtbot, window, Qt.Key.Key_I)
    # Remembered for the next window.
    from laica.ui.shortcuts import ActionRegistry

    w2 = MainWindow(window.store, ActionRegistry())
    qtbot.addWidget(w2)
    w2.show()
    assert not w2.statusBar().isVisible()
    w2.close()
    press(qtbot, window, Qt.Key.Key_Tab)
    assert window.statusBar().isVisible() and window.menuBar().isVisible()


def test_tab_in_dialog_keeps_focus_behaviour(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    from laica.ui.settings_dialog import SettingsDialog

    d = SettingsDialog(window, window.store)
    window.registry.attach(d)
    d.show()
    d.auto_advance.setFocus()
    qtbot.waitUntil(d.isVisible)
    press(qtbot, window, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is not d.auto_advance
    assert window.statusBar().isVisible()
    d.close()


# -- US7: show in file manager, copy path (T056) ------------------------------------------


def _select_key(window: MainWindow, key: str) -> None:
    row = window.proxy.row_of(key)
    assert row is not None
    window.gallery.list.select_row(row)


def test_reveal_uses_jpeg_of_pair(qtbot, window: MainWindow, sample_folder: Path, monkeypatch) -> None:  # noqa: ANN001
    from laica.platform import reveal as rv

    open_and_wait(qtbot, window, sample_folder)
    shown: list[Path] = []
    monkeypatch.setattr(rv, "reveal", lambda path, platform=None: shown.append(path) or True)
    pair = next(it for it in window.model.items if it.jpeg_files and it.raw_files)
    _select_key(window, pair.base_key)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier | SHIFT)
    assert shown == [sample_folder.resolve() / pair.jpeg_files[0].name]


def test_copy_path(qtbot, window: MainWindow, sample_folder: Path) -> None:  # noqa: ANN001
    open_and_wait(qtbot, window, sample_folder)
    raw_only = next(it for it in window.model.items if it.raw_files and not it.jpeg_files)
    _select_key(window, raw_only.base_key)
    window.gallery.list.setFocus()
    press(qtbot, window, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier | SHIFT)
    expected = str(sample_folder.resolve() / raw_only.raw_files[0].name)
    assert QApplication.clipboard().text() == expected
    # Large view: the shown item.
    pair = next(it for it in window.model.items if it.jpeg_files and it.raw_files)
    _select_key(window, pair.base_key)
    window.open_loupe()
    press(qtbot, window, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier | SHIFT)
    assert QApplication.clipboard().text() == str(sample_folder.resolve() / pair.jpeg_files[0].name)


def test_reveal_menu_label(window: MainWindow) -> None:
    from laica.platform.reveal import reveal_label

    texts = [a.text().split("\t")[0] for a in window.menus["File"].actions()]
    assert reveal_label() in texts and "Copy file path" in texts
