"""Settings ▸ Storage: what LAICA created, and deleting all LAICA data after the typed word."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from tests.helpers.trees import quickstart_tree
from tests.ui.conftest import open_and_wait
from tests.ui.test_anonymous_mode import Env, _window, env  # noqa: F401 - fixture


def test_storage_page_lists_laicas_files(qtbot, env: Env) -> None:  # noqa: ANN001, F811
    from laica.ui.settings_dialog import PAGES, SettingsDialog

    w = _window(qtbot, env)
    open_and_wait(qtbot, w, quickstart_tree(env.photos / "shoot"))
    d = SettingsDialog(w, w.store, on_delete_all=lambda: None)
    assert "Storage" in PAGES
    rows = [d.storage_tree.topLevelItem(i).text(0) for i in range(d.storage_tree.topLevelItemCount())]
    assert "Catalog" in rows and "People" in rows and "Thumbnail cache" in rows
    d.reject()
    w.shutdown()
    w.general_store.close()


def test_delete_all_data_after_the_typed_word(qtbot, env: Env) -> None:  # noqa: ANN001, F811
    w = _window(qtbot, env)
    open_and_wait(qtbot, w, quickstart_tree(env.photos / "shoot"))
    quits: list[bool] = []
    w._quit = lambda: quits.append(True)
    w._reset_override = lambda: ("yes please", False)  # not the word: nothing happens
    w.delete_all_data()
    assert not quits and (env.data / "sessions.sqlite3").exists()
    w._reset_override = lambda: None  # cancelled
    w.delete_all_data()
    assert not quits
    w._reset_override = lambda: ("confirm", False)
    w.delete_all_data()
    QApplication.processEvents()
    assert quits == [True] and w.reset_result == []
    assert not env.data.exists() or not any(env.data.iterdir())
    assert not env.cache.exists() or not any(env.cache.iterdir())
    assert sorted(p.name for p in (env.photos / "shoot").iterdir())  # the photos are untouched
