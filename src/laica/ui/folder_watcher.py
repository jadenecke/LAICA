"""Watch the open folder for changes (research R10).

A ``QFileSystemWatcher`` on the single open directory, debounced to 500 ms. When the folder
disappears (e.g. a card or network drive disconnects), the watcher polls until it is back.

The watcher itself lives on a small background ``QThread``: on macOS, adding a large directory
can take tens of milliseconds, which would otherwise stall the GUI thread (FR-030).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QThread, QTimer, Signal, Slot

DEBOUNCE_MS = 500
POLL_MS = 3000


class _WatchWorker(QObject):
    changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._watcher: QFileSystemWatcher | None = None

    @Slot(str)
    def watch(self, path: str) -> None:
        if self._watcher is None:
            self._watcher = QFileSystemWatcher(self)
            self._watcher.directoryChanged.connect(self.changed)
        old = self._watcher.directories()
        if old:
            self._watcher.removePaths(old)
        if path:
            self._watcher.addPath(path)


class FolderWatcher(QObject):
    changed = Signal()
    availability_changed = Signal(bool)
    _request = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._thread = QThread()
        self._thread.setObjectName("laica-folder-watcher")
        self._worker = _WatchWorker()
        self._worker.moveToThread(self._thread)
        self._request.connect(self._worker.watch)
        self._worker.changed.connect(self._on_dir_changed)
        self._thread.start()
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(DEBOUNCE_MS)
        self._debounce.timeout.connect(self.changed)
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._check_back)
        self.folder: Path | None = None
        self.available = True

    def watch(self, folder: Path) -> None:
        self._debounce.stop()
        self._poll.stop()
        self.folder = Path(folder)
        self.available = True
        self._request.emit(str(self.folder))

    def stop(self) -> None:
        self._debounce.stop()
        self._poll.stop()
        self.folder = None
        if self._thread.isRunning():
            self._request.emit("")

    def shutdown(self) -> None:
        self.stop()
        self._thread.quit()
        self._thread.wait(2000)

    def _on_dir_changed(self, _path: str) -> None:
        if self.folder is None:
            return
        if not self.folder.is_dir():
            self._set_available(False)
            self._poll.start()
        self._debounce.start()

    def _check_back(self) -> None:
        if self.folder is not None and self.folder.is_dir():
            self._poll.stop()
            self._request.emit(str(self.folder))
            self._set_available(True)
            self._debounce.start()

    def _set_available(self, available: bool) -> None:
        if available != self.available:
            self.available = available
            self.availability_changed.emit(available)

    def mark_unavailable(self) -> None:
        """Called when a rescan failed; start polling until the folder is back."""
        self._set_available(False)
        self._poll.start()
