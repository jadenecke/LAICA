"""Small Qt helpers: PIL → QImage, and delivering worker results on the GUI thread."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PIL import Image
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage


def pil_to_qimage(img: Image.Image) -> QImage:
    """Convert an RGB PIL image to a QImage that owns its data (safe off the GUI thread)."""
    if img.mode != "RGB":
        img = img.convert("RGB")
    data = img.tobytes("raw", "RGB")
    qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888)
    return qimg.copy()


class GuiBridge(QObject):
    """Emit from any thread; the callback runs on the GUI thread (queued connection)."""

    _call = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self._call.connect(self._run, Qt.ConnectionType.QueuedConnection)

    def post(self, fn: Callable[[Any], None], arg: Any = None) -> None:
        self._call.emit(fn, arg)

    @staticmethod
    def _run(fn: Callable[[Any], None], arg: Any) -> None:
        fn(arg)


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
