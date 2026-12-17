"""Watch the open folder for changes (research R10).

A plain background thread checks the open directory once a second with ``os.stat`` and reports
changes, debounced to 500 ms. When the folder disappears (e.g. a card or network drive
disconnects), it is reported as unavailable and reported back once it is readable again.

Why polling instead of ``QFileSystemWatcher``: adding a large directory to Qt's watcher takes
tens of milliseconds inside a C++ call that keeps Python's interpreter lock, which stalls the
GUI thread even when it is done on another thread (FR-030). ``os.stat`` releases the lock, also
works on network shares where native change notification is unreliable, and a hanging drive only
blocks this thread.

Feature 012: every scanned directory of the tree is polled the same way (one ``stat`` each per
tick); the opened directory alone decides availability, a changed or vanished subfolder is a
change. New subfolders show up through their parent's modification time. A directory's modification
time changes when entries are added, removed or renamed. File systems with coarse timestamps
(FAT: 2 s) could hide a second change within the same tick, so while the timestamp is recent the
entry names are compared too.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal

DEBOUNCE_MS = 500
POLL_S = 1.0
_FRESH_NS = 3_000_000_000  # compare entry names while the directory mtime is younger than this

_Signature = tuple[tuple[int, int, int], frozenset[str] | None]


def _signature(folder: Path) -> _Signature | None:
    """(mtime, inode, device) plus the entry names while the mtime is recent; None if unreadable."""
    try:
        st = os.stat(folder)
        names = frozenset(os.listdir(folder)) if time.time_ns() - st.st_mtime_ns < _FRESH_NS else None
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_ino, st.st_dev), names


def _differs(old: _Signature, new: _Signature) -> bool:
    if old[0] != new[0]:
        return True
    return old[1] is not None and new[1] is not None and old[1] != new[1]


class FolderWatcher(QObject):
    changed = Signal()
    availability_changed = Signal(bool)
    _observed = Signal(str)  # "changed" | "gone" | "back", emitted from the polling thread

    def __init__(self, poll_s: float = POLL_S, debounce_ms: int = DEBOUNCE_MS) -> None:
        super().__init__()
        self._poll_s = poll_s
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stopped = False
        self._watched: tuple[int, Path, tuple[Path, ...]] | None = None  # (generation, folder, subfolders)
        self._generation = 0
        self.folder: Path | None = None
        self.available = True
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(debounce_ms)
        self._debounce.timeout.connect(self.changed)
        self._observed.connect(self._on_observed, Qt.ConnectionType.QueuedConnection)
        self._thread = threading.Thread(target=self._run, name="laica-folder-watcher", daemon=True)
        self._thread.start()

    # -- GUI thread ----------------------------------------------------------------------

    def watch(self, folder: Path, directories: Sequence[str] | None = None) -> None:
        """Watch ``folder`` and its scanned subfolders (``directories``: relative, "" = folder)."""
        self._debounce.stop()
        self.folder = Path(folder)
        self.available = True
        subs = tuple(self.folder / d for d in (directories or ()) if d)
        with self._lock:
            self._generation += 1
            self._watched = (self._generation, self.folder, subs)
        self._wake.set()

    def stop(self) -> None:
        self._debounce.stop()
        self.folder = None
        with self._lock:
            self._generation += 1
            self._watched = None

    def shutdown(self) -> None:
        self.stop()
        with self._lock:
            self._stopped = True
        self._wake.set()
        self._thread.join(2.0)

    def mark_unavailable(self) -> None:
        """Called when a rescan failed; reported back once the folder is readable again."""
        self._set_available(False)

    def _on_observed(self, what: str) -> None:
        if self.folder is None:
            return
        if what == "gone":
            self._set_available(False)
        elif what == "back":
            self._set_available(True)
        self._debounce.start()

    def _set_available(self, available: bool) -> None:
        if available != self.available:
            self.available = available
            self.availability_changed.emit(available)

    # -- polling thread ------------------------------------------------------------------

    def _run(self) -> None:
        generation = -1
        last: _Signature | None = None
        sub_last: list[_Signature | None] = []
        while True:
            self._wake.wait(self._poll_s)
            self._wake.clear()
            with self._lock:
                if self._stopped:
                    return
                watched = self._watched
            if watched is None:
                generation = -1
                continue
            gen, folder, subs = watched
            current = _signature(folder)
            sub_now = [_signature(d) for d in subs]
            if gen != generation:  # newly watched: this is the baseline
                generation, last, sub_last = gen, current, sub_now
                continue
            present = current is not None
            if present != self.available:  # self.available is a plain bool set on the GUI thread
                self._observed.emit("back" if present else "gone")
            elif current is not None and (last is None or _differs(last, current) or any(
                    (a is None) != (b is None) or (a is not None and b is not None and _differs(a, b))
                    for a, b in zip(sub_last, sub_now, strict=True))):
                self._observed.emit("changed")
            last, sub_last = current, sub_now
