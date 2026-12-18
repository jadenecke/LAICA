"""Feature 013: anonymous sessions (contracts/trace-guarantees.md, quickstart N1–N6).

Every test uses its own LAICA data and cache folders in ``tmp_path`` (``LAICA_DATA_DIR`` /
``LAICA_CACHE_DIR``); the user's real LAICA data is never opened.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from laica.core import anonymous
from laica.core.models import Mark
from laica.core.session_store import SessionStore
from laica.ui import gc_guard
from laica.ui.main_window import MainWindow
from laica.ui.shortcuts import ActionRegistry
from laica.ui.theme import apply_theme
from tests.helpers import traces
from tests.helpers.trees import quickstart_tree
from tests.ui.conftest import press


class Env:
    def __init__(self, root: Path) -> None:
        self.data = root / "laica-data"
        self.cache = root / "laica-cache"
        self.photos = root / "photos"
        self.vault = root / "vault"
        self.vault.mkdir(parents=True)

    @property
    def dirs(self) -> list[Path]:
        return [self.data, self.cache]


def _checkpoint(path: Path) -> None:
    if path.exists():
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()


def _stable(snap: dict[str, str]) -> dict[str, str]:
    """SQLite's -wal / -shm files come and go with connections; their content is checkpointed."""
    return {k: v for k, v in snap.items() if not k.endswith(("-wal", "-shm"))}


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    e = Env(tmp_path)
    monkeypatch.setenv("LAICA_DATA_DIR", str(e.data))
    monkeypatch.setenv("LAICA_CACHE_DIR", str(e.cache))
    return e


def _window(qtbot, env: Env) -> MainWindow:  # noqa: ANN001
    app = QApplication.instance()
    assert app is not None
    if app.property("laica_themed") is None:
        apply_theme(app)  # type: ignore[arg-type]
        app.setProperty("laica_themed", True)
    gc_guard.install(app)  # type: ignore[arg-type]
    store = SessionStore(env.data / "sessions.sqlite3")
    for k, v in (("rejects.level", "off"), ("subjects.enabled", "false"), ("descriptions.enabled", "false")):
        store.set_setting(k, v)
    w = MainWindow(store, ActionRegistry())
    w._consent_override = False
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


@pytest.fixture
def window(qtbot, env: Env) -> Iterator[MainWindow]:  # noqa: ANN001
    w = _window(qtbot, env)
    yield w
    w.shutdown()
    w.close()
    w.deleteLater()
    QApplication.processEvents()
    w.general_store.close()


def _open_anonymously(qtbot, w: MainWindow, folder: Path, dataset: Path) -> None:  # noqa: ANN001
    answers = [folder, dataset]
    w._pick_override = lambda _title: answers.pop(0) if answers else None
    w.open_anonymous_folder()
    qtbot.waitUntil(lambda: w.session is not None and w.metadata_settled, timeout=10000)


def _mark(qtbot, w: MainWindow, key: str, qt_key: Qt.Key) -> None:  # noqa: ANN001
    w.gallery.list.select_row(w.proxy.row_of(key))
    w.gallery.list.setFocus()
    press(qtbot, w, qt_key)


# -- US1: cull anonymously, no trace --------------------------------------------------------------


def test_an_anonymous_session_leaves_no_trace_in_laicas_folders(qtbot, env: Env) -> None:  # noqa: ANN001
    w = _window(qtbot, env)
    w.store.set_setting("thumbnail_size", "256")  # a user setting, read as a starting value
    folder = quickstart_tree(env.photos / "Secret shoot")
    _checkpoint(env.data / "sessions.sqlite3")
    _checkpoint(env.data / "people.sqlite3")
    before = _stable(traces.snapshot(env.dirs))
    dataset = env.vault / anonymous.default_name()
    _open_anonymously(qtbot, w, folder, dataset)
    assert w.anonymous and w.windowTitle().endswith("Anonymous")
    assert not w.status.anonymous_item.isHidden() and w.status.dataset_path == str(dataset)
    assert w.store.get_setting("thumbnail_size") == "256"  # read from the general settings
    _mark(qtbot, w, "card2/img_0001", Qt.Key.Key_P)
    _mark(qtbot, w, "card10/img_0002", Qt.Key.Key_X)
    qtbot.waitUntil(lambda: w.grouping is not None and w.grouping_settled, timeout=20000)
    w.status.show_anonymous()
    w.shutdown()
    w.close()
    QApplication.processEvents()
    after = _stable(traces.snapshot(env.dirs))
    assert traces.diff(before, after) == []
    assert traces.contains(env.dirs, ["Secret shoot", "IMG_0001", "Card10"]) == []
    # Only the dataset file is left in its folder, and it holds the session.
    assert sorted(p.name for p in env.vault.iterdir()) == [dataset.name]
    store = SessionStore(dataset, anonymous=True)
    marks = store.stored_marks(folder)
    assert marks["card2/img_0001"][0] is Mark.KEEP and marks["card10/img_0002"][0] is Mark.REJECT
    assert store.load_groups(folder)
    store.close()
    conn = sqlite3.connect(dataset)  # the thumbnails are kept inside the dataset (one file)
    assert conn.execute("SELECT COUNT(*) FROM dataset_thumb").fetchone()[0] > 0
    conn.close()
    general = SessionStore(env.data / "sessions.sqlite3")
    assert general.get_setting("recent.folders") == "[]"
    general.close()
    w.general_store.close()


def test_the_dataset_may_not_be_inside_the_photo_folder(qtbot, window: MainWindow, env: Env) -> None:  # noqa: ANN001
    folder = quickstart_tree(env.photos / "shoot")
    answers = [folder, folder / "Card2" / "x.laica", None]
    window._pick_override = lambda _title: answers.pop(0)
    messages: list[str] = []
    window.notify = lambda text, *a, **k: messages.append(text)  # type: ignore[method-assign]
    window.open_anonymous_folder()
    assert not window.anonymous and window.session is None
    assert any("inside the photo folder" in m for m in messages)
    assert not (folder / "Card2" / "x.laica").exists()


# -- US2: nothing flows in, nothing flows back ------------------------------------------------------


def test_nothing_of_the_general_data_flows_in_or_back(qtbot, window: MainWindow, env: Env) -> None:  # noqa: ANN001
    from tests.ui.conftest import open_and_wait

    folder = quickstart_tree(env.photos / "shoot")
    open_and_wait(qtbot, window, folder)  # normal session first: decisions in the general catalog
    _mark(qtbot, window, "card2/img_0001", Qt.Key.Key_X)
    _mark(qtbot, window, "img_0002", Qt.Key.Key_P)
    qtbot.waitUntil(lambda: window.grouping is not None and window.grouping_settled, timeout=20000)
    anna = window.people.store.new_person("Anna Example")
    window.people.store.save_persons([anna])
    dataset = env.vault / anonymous.default_name()
    _open_anonymously(qtbot, window, folder, dataset)
    assert all(it.mark is Mark.NONE and not it.rating for it in window.model.items)
    assert window.restore_banner is None
    assert window.people.store.persons() == [] and window.people.persons == {}
    window._persist_queue.submit(lambda: None).result()
    data = dataset.read_bytes()  # committed data is in the file itself (rollback journal)
    assert b"Anna Example" not in data
    assert window.store.stored_marks(folder) == {k: (Mark.NONE, 0) for k in window.store.stored_marks(folder)}
    # Decisions made anonymously never show up in normal mode.
    _mark(qtbot, window, "card10/img_0003", Qt.Key.Key_P)
    open_and_wait(qtbot, window, folder)
    assert not window.anonymous
    assert window.model.item("card10/img_0003").mark is Mark.NONE
    assert window.model.item("card2/img_0001").mark is Mark.REJECT  # the normal session as it was
    assert [p.name for p in window.people.store.persons()] == ["Anna Example"]


# -- US3: continue a dataset -------------------------------------------------------------------------


def test_reopen_a_dataset_and_locate_a_moved_folder(qtbot, window: MainWindow, env: Env) -> None:  # noqa: ANN001
    import shutil

    from tests.ui.conftest import open_and_wait

    folder = quickstart_tree(env.photos / "shoot")
    dataset = env.vault / "job.laica"
    _open_anonymously(qtbot, window, folder, dataset)
    _mark(qtbot, window, "card2/img_0004", Qt.Key.Key_P)
    qtbot.waitUntil(lambda: window.grouping is not None and window.grouping_settled, timeout=20000)
    groups = sorted(g.members for g in window.grouping.groups)
    open_and_wait(qtbot, window, env.photos / "shoot")  # back to normal mode in between
    assert not window.anonymous and window.model.item("card2/img_0004").mark is Mark.NONE
    window.open_anonymous_dataset(dataset)
    qtbot.waitUntil(lambda: window.anonymous and window.session is not None and window.metadata_settled,
                    timeout=10000)
    assert window.model.item("card2/img_0004").mark is Mark.KEEP
    qtbot.waitUntil(lambda: window.grouping is not None, timeout=10000)
    assert sorted(g.members for g in window.grouping.groups) == groups
    # The folder moves; the dataset asks where it is now and continues there.
    open_and_wait(qtbot, window, env.photos / "shoot")
    moved = env.photos / "renamed"
    shutil.move(str(folder), str(moved))
    window._pick_override = lambda _title: moved
    window.open_anonymous_dataset(dataset)
    qtbot.waitUntil(lambda: window.anonymous and window.session is not None and window.metadata_settled,
                    timeout=10000)
    assert window.session.folder_path == moved.resolve()
    assert window.model.item("card2/img_0004").mark is Mark.KEEP
    assert anonymous.read_identity(dataset).folder == moved.resolve()


def test_a_file_that_is_no_dataset_is_refused(qtbot, window: MainWindow, env: Env) -> None:  # noqa: ANN001
    other = env.vault / "notes.laica"
    other.write_text("hello")
    messages: list[str] = []
    window.notify = lambda text, *a, **k: messages.append(text)  # type: ignore[method-assign]
    window.open_anonymous_dataset(other)
    assert messages == ["This is not an anonymous LAICA dataset"] and not window.anonymous
    assert other.read_text() == "hello"


# -- US4: delete without trace -----------------------------------------------------------------------


def test_deleting_the_dataset_leaves_no_trace(qtbot, window: MainWindow, env: Env) -> None:  # noqa: ANN001
    folder = quickstart_tree(env.photos / "Private event")
    _checkpoint(env.data / "sessions.sqlite3")
    _checkpoint(env.data / "people.sqlite3")
    before = _stable(traces.snapshot(env.dirs))
    dataset = env.vault / "event.laica"
    _open_anonymously(qtbot, window, folder, dataset)
    _mark(qtbot, window, "card10/detail/img_0001", Qt.Key.Key_X)
    qtbot.waitUntil(lambda: window.grouping is not None and window.grouping_settled, timeout=20000)
    window.ask_delete_dataset = lambda _p: True  # type: ignore[method-assign]
    press(qtbot, window, Qt.Key.Key_Delete,
          Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier)
    assert not window.anonymous and window.session is None
    assert list(env.vault.iterdir()) == []
    assert sorted(p.name for p in folder.rglob("*.JPG")) != []  # the photos are untouched
    _checkpoint(env.data / "sessions.sqlite3")
    after = _stable(traces.snapshot(env.dirs))
    assert traces.diff(before, after) == []
    assert traces.contains(env.dirs, ["Private event", "IMG_0001", "Detail"]) == []


def test_delete_needs_an_open_dataset_and_a_confirmation(qtbot, window: MainWindow, env: Env) -> None:  # noqa: ANN001
    messages: list[str] = []
    window.notify = lambda text, *a, **k: messages.append(text)  # type: ignore[method-assign]
    window.delete_anonymous_dataset()
    assert messages == ["No anonymous dataset is open"]
    folder = quickstart_tree(env.photos / "shoot")
    dataset = env.vault / "keep.laica"
    _open_anonymously(qtbot, window, folder, dataset)
    window.ask_delete_dataset = lambda _p: False  # type: ignore[method-assign]
    window.delete_anonymous_dataset()
    assert window.anonymous and dataset.exists()
