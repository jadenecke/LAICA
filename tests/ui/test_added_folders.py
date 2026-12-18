"""Feature 016: more folders in one session, normal and anonymous."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from laica.core.models import Mark
from laica.ui.main_window import MainWindow
from tests.helpers.trees import START, Shot, make_tree, quickstart_tree, series
from tests.ui.conftest import open_and_wait, press
from tests.ui.test_anonymous_mode import Env, _window, env  # noqa: F401 - fixture


def _added(tmp_path: Path) -> Path:
    from datetime import timedelta

    return make_tree(tmp_path / "Second card", series("", 3, START + timedelta(hours=2)) + [Shot("sub/IMG_9")])


def _keys(window: MainWindow) -> list[str]:
    return [window.proxy.key_at(r) for r in range(window.proxy.rowCount())]


def _mark(qtbot, window: MainWindow, key: str, qt_key: Qt.Key) -> None:  # noqa: ANN001
    window.gallery.list.select_row(window.proxy.row_of(key))
    window.gallery.list.setFocus()
    press(qtbot, window, qt_key)


def _reopen(qtbot, window: MainWindow, folder: Path) -> None:  # noqa: ANN001
    before = window.session
    window.open_folder(folder)
    qtbot.waitUntil(lambda: window.session is not None and window.session is not before and window.metadata_settled,
                    timeout=10000)


def _add(qtbot, window: MainWindow, folder: Path) -> None:  # noqa: ANN001
    before = window.session
    window._pick_override = lambda _title: folder
    window.add_folder_to_session()
    qtbot.waitUntil(lambda: window.session is not None and window.session is not before and window.metadata_settled,
                    timeout=10000)


def test_add_a_folder_and_keep_its_decisions(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    root = quickstart_tree(tmp_path / "tree")
    second = _added(tmp_path)
    open_and_wait(qtbot, window, root)
    _add(qtbot, window, second)
    base = second.resolve().as_posix().lower()
    keys = _keys(window)
    assert len(keys) == 15 + 4 and keys[-4:] == [f"{base}/img_0001", f"{base}/img_0002", f"{base}/img_0003",
                                                  f"{base}/sub/img_9"]
    heads = [(h.folder, window.gallery.list.folder_title(h.folder)) for h in window.gallery.list.folder_header_rects()]
    assert heads[-2:] == [(second.resolve().as_posix(), "Second card"),
                          (f"{second.resolve().as_posix()}/sub", "Second card › sub")]
    assert window.windowTitle().startswith("tree + 1 folder")
    _mark(qtbot, window, f"{base}/img_0002", Qt.Key.Key_P)
    _reopen(qtbot, window, root)  # the added folder belongs to the session
    assert window.model.item(f"{base}/img_0002").mark is Mark.KEEP
    # Not connected (renamed away): its photos are neither shown nor forgotten.
    gone = tmp_path / "unplugged"
    second.rename(gone)
    _reopen(qtbot, window, root)
    _reopen(qtbot, window, root)  # twice: would prune what the first flagged missing
    assert len(_keys(window)) == 15 and not any(it.missing for it in window.model.items)
    gone.rename(second)
    _reopen(qtbot, window, root)
    assert window.model.item(f"{base}/img_0002").mark is Mark.KEEP
    # Removed from the session: hidden, decisions kept for a re-add.
    before = window.session
    window._pick_override = lambda _title: second
    window.remove_folder_from_session()
    qtbot.waitUntil(lambda: window.session is not None and window.session is not before and window.metadata_settled,
                    timeout=10000)
    assert len(_keys(window)) == 15 and not window.session.roots
    _add(qtbot, window, second)
    assert window.model.item(f"{base}/img_0002").mark is Mark.KEEP


def test_refused_folders(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    root = quickstart_tree(tmp_path / "tree")
    open_and_wait(qtbot, window, root)
    for folder, why in ((root, "already part"), (root / "Card2", "already part"),
                        (tmp_path, "contains the opened folder")):
        assert why in (window.added_folder_problem(folder) or ""), folder
    second = _added(tmp_path)
    _add(qtbot, window, second)
    assert "already part" in (window.added_folder_problem(second / "sub") or "")


def test_export_target_inside_an_added_folder_is_refused(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    import pytest

    from laica.core.export import ExportTargetError, plan_export

    root = quickstart_tree(tmp_path / "tree")
    second = _added(tmp_path)
    open_and_wait(qtbot, window, root)
    _add(qtbot, window, second)
    qtbot.waitUntil(lambda: window.grouping is not None, timeout=10000)
    with pytest.raises(ExportTargetError):
        plan_export(window.session, window.grouping, second / "out")


def test_added_folders_in_an_anonymous_session_stay_in_the_dataset(qtbot, env: Env) -> None:  # noqa: ANN001, F811
    from tests.helpers import traces
    from tests.ui.test_anonymous_mode import _open_anonymously

    w = _window(qtbot, env)
    root = quickstart_tree(env.photos / "Private")
    second = make_tree(env.photos / "Private extra", series("", 2))
    dataset = env.vault / "d.laica"
    _open_anonymously(qtbot, w, root, dataset)
    _add(qtbot, w, second)
    assert w.anonymous and len(w.session.roots) == 1 and w.proxy.rowCount() == 17
    w.open_folder(env.photos / "Private")  # back to normal mode for the same folder: nothing added there
    qtbot.waitUntil(lambda: w.session is not None and w.metadata_settled, timeout=10000)
    assert not w.anonymous and w.session.roots == [] and w.proxy.rowCount() == 15
    w.open_anonymous_dataset(dataset)
    qtbot.waitUntil(lambda: w.anonymous and w.session is not None and w.metadata_settled, timeout=10000)
    assert [r.name for r in w.session.roots] == ["Private extra"] and w.proxy.rowCount() == 17
    w.shutdown()
    w.general_store.close()
    # Only the normal opening in between wrote to the general catalog, and it knows no added folder.
    import sqlite3

    conn = sqlite3.connect(env.data / "sessions.sqlite3")
    assert conn.execute("SELECT COUNT(*) FROM session_root").fetchone()[0] == 0
    conn.close()
    assert traces.contains(env.dirs, ["Private extra"]) == []
