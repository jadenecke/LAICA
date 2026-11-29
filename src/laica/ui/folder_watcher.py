"""Watch the open folder for changes (research R10).

A ``QFileSystemWatcher`` on the single open directory, debounced to 500 ms. When the folder
disappears (e.g. a card or network drive disconnects), the watcher polls until it is back.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

DEBOUNCE_MS = 500
POLL_MS = 3000


class FolderWatcher(QObject):
    changed = Signal()
    availability_changed = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._on_dir_changed)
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
        self.stop()
        self.folder = Path(folder)
        self.available = True
        self._watcher.addPath(str(self.folder))

    def stop(self) -> None:
        paths = self._watcher.directories()
        if paths:
            self._watcher.removePaths(paths)
        self._debounce.stop()
        self._poll.stop()
        self.folder = None

    def _on_dir_changed(self, _path: str) -> None:
        if self.folder is not None and not self.folder.is_dir():
            self._set_available(False)
            self._poll.start()
        self._debounce.start()

    def _check_back(self) -> None:
        if self.folder is not None and self.folder.is_dir():
            self._poll.stop()
            self._watcher.addPath(str(self.folder))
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
