"""Run Python's cyclic garbage collector on the GUI thread only.

Python starts a collection on whichever thread happens to allocate. When that is a worker
thread, the collector walks PySide wrappers (``SbkObject_tp_traverse``) while the GUI thread may be
destroying the Qt objects behind them, which crashes the process now and then. Here automatic
collection is switched off and a timer on the GUI thread collects with the usual thresholds, so
the work and its timing stay the same as Python's default. Objects that exist when the collector
is installed are frozen (``gc.freeze``), so full collections stay short.
"""

from __future__ import annotations

import gc

from PySide6.QtCore import QObject, QTimer

CHECK_MS = 100


class GuiThreadGarbageCollector(QObject):
    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.threshold = gc.get_threshold()
        gc.disable()
        # Everything alive now (imported modules, Qt wrappers, the theme) lives as long as the
        # app; moving it out of the collector's reach keeps full collections short on the GUI
        # thread (they scan only objects created later).
        gc.collect()
        gc.freeze()
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_MS)
        self._timer.timeout.connect(self.check)
        self._timer.start()

    def check(self) -> None:
        c0, c1, c2 = gc.get_count()
        t0, t1, t2 = self.threshold
        if c0 <= t0:
            return
        if c1 > t1 and c2 > t2:
            gc.collect(2)
        elif c1 > t1:
            gc.collect(1)
        else:
            gc.collect(0)


def install(app: QObject) -> GuiThreadGarbageCollector:
    """Idempotent: one collector per application object."""
    existing = app.findChild(GuiThreadGarbageCollector)
    if isinstance(existing, GuiThreadGarbageCollector):
        return existing
    return GuiThreadGarbageCollector(app)
