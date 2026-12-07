"""Small Qt helpers: PIL → QImage, and delivering worker results on the GUI thread."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from PIL import Image
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QImage

from laica.imaging.decode_pool import PackedImage

log = logging.getLogger(__name__)


def pil_to_qimage(img: Image.Image) -> QImage:
    """Convert an RGB PIL image to a QImage that owns its data (safe off the GUI thread)."""
    if img.mode != "RGB":
        img = img.convert("RGB")
    data = img.tobytes("raw", "RGB")
    qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888)
    # Qt's native 32-bit format: painting and QPixmap conversion need no further conversion.
    return qimg.convertToFormat(QImage.Format.Format_RGB32)


def packed_to_qimage(packed: PackedImage) -> QImage:
    """Wrap pixels already in ``Format_RGB32`` layout; the copy makes the QImage own its data."""
    w, h = packed.width, packed.height
    return QImage(packed.data, w, h, w * 4, QImage.Format.Format_RGB32).copy()


class GuiBridge(QObject):
    """Post work from any thread; it runs on the GUI thread in time-boxed slices.

    Qt would deliver all queued cross-thread events back-to-back, so a burst of worker results
    (e.g. 1,000 metadata reads) could stall the event loop. Here results are queued and drained at
    most ``SLICE_MS`` at a time, so input and painting stay responsive (FR-030).
    """

    SLICE_MS = 8.0
    SAFETY_MS = 50  # a lost wake-up (feature 008) is caught by this poll on the GUI thread
    _wake = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._queue: deque[tuple[Callable[[Any], None], Any]] = deque()
        self._lock = threading.Lock()
        self._scheduled = False
        self.closed = False  # set on shutdown: queued work is dropped
        self._wake.connect(self._drain, Qt.ConnectionType.QueuedConnection)
        # Safety net: a wake-up signal emitted from a Python worker thread is, very rarely, not
        # delivered; then nothing posted afterwards would ever run (a folder "Opening …" forever).
        self._safety = QTimer(self)
        self._safety.setInterval(self.SAFETY_MS)
        self._safety.timeout.connect(self._poll)
        self._safety.start()
    def post(self, fn: Callable[[Any], None], arg: Any = None) -> None:
        with self._lock:
            self._queue.append((fn, arg))
            if self._scheduled:
                return
            self._scheduled = True
        self._wake.emit()

    def _poll(self) -> None:
        with self._lock:
            waiting = bool(self._queue)
        if waiting:
            self._drain()

    def _drain(self) -> None:
        deadline = time.perf_counter() + self.SLICE_MS / 1000
        while True:
            with self._lock:
                if not self._queue:
                    self._scheduled = False
                    return
                fn, arg = self._queue.popleft()
            if not self.closed:
                try:
                    fn(arg)
                except Exception:  # one failing handler must not stop every later delivery
                    log.exception("A background result could not be applied")
            if time.perf_counter() >= deadline:
                QTimer.singleShot(0, self._drain)  # let input and painting run first
                return


def run_in_thread(bridge: GuiBridge, fn: Callable[[], Any], on_done: Callable[[Any], None]) -> threading.Thread:
    """Run ``fn`` on a background thread; ``on_done(result_or_exception)`` runs on the GUI thread."""

    def target() -> None:
        try:
            result: Any = fn()
        except Exception as exc:  # noqa: BLE001 - delivered to on_done
            result = exc
        bridge.post(on_done, result)

    t = threading.Thread(target=target, daemon=True, name="laica-task")
    t.start()
    return t
