"""Folder watcher (research R10): changes, disappearance and return of the open folder."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from laica.ui.folder_watcher import FolderWatcher


@pytest.fixture
def watcher(qtbot) -> Iterator[FolderWatcher]:  # noqa: ANN001
    w = FolderWatcher(poll_s=0.05, debounce_ms=50)
    yield w
    w.shutdown()


def test_added_and_renamed_files_are_reported(qtbot, watcher: FolderWatcher, tmp_path: Path) -> None:  # noqa: ANN001
    folder = tmp_path / "shoot"
    folder.mkdir()
    (folder / "A.JPG").write_bytes(b"x")
    watcher.watch(folder)
    qtbot.wait(200)  # baseline taken
    with qtbot.waitSignal(watcher.changed, timeout=3000):
        (folder / "B.JPG").write_bytes(b"x")
    qtbot.wait(200)
    with qtbot.waitSignal(watcher.changed, timeout=3000):
        (folder / "B.JPG").rename(folder / "C.JPG")


def test_unchanged_folder_is_quiet(qtbot, watcher: FolderWatcher, tmp_path: Path) -> None:  # noqa: ANN001
    watcher.watch(tmp_path)
    with qtbot.assertNotEmitted(watcher.changed, wait=400):
        pass


def test_disappearing_and_returning_folder(qtbot, watcher: FolderWatcher, tmp_path: Path) -> None:  # noqa: ANN001
    folder = tmp_path / "card"
    folder.mkdir()
    watcher.watch(folder)
    qtbot.wait(200)
    with qtbot.waitSignal(watcher.availability_changed, timeout=3000) as gone:
        shutil.rmtree(folder)
    assert gone.args == [False] and not watcher.available
    with qtbot.waitSignal(watcher.availability_changed, timeout=3000) as back:
        folder.mkdir()
    assert back.args == [True] and watcher.available


def test_stop_ends_reports(qtbot, watcher: FolderWatcher, tmp_path: Path) -> None:  # noqa: ANN001
    watcher.watch(tmp_path)
    qtbot.wait(200)
    watcher.stop()
    with qtbot.assertNotEmitted(watcher.changed, wait=400):
        (tmp_path / "X.JPG").write_bytes(b"x")


def test_changes_in_subfolders_are_reported(qtbot, watcher: FolderWatcher, tmp_path: Path) -> None:  # noqa: ANN001
    """Feature 012: every scanned subfolder is watched; a new one shows through its parent."""
    folder = tmp_path / "shoot"
    (folder / "A" / "deep").mkdir(parents=True)
    watcher.watch(folder, ["", "A", "A/deep"])
    qtbot.wait(200)
    with qtbot.waitSignal(watcher.changed, timeout=3000):
        (folder / "A" / "deep" / "X.JPG").write_bytes(b"x")
    qtbot.wait(200)
    with qtbot.waitSignal(watcher.changed, timeout=3000):
        (folder / "A" / "new").mkdir()
    qtbot.wait(200)
    with qtbot.waitSignal(watcher.changed, timeout=3000):
        shutil.rmtree(folder / "A" / "deep")
    assert watcher.available
