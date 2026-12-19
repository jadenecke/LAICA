"""Subjects and objects in the window (feature 007).

The window owns one ``SubjectsController``. It loads the folder's cached results, analyses the
photos that have none (decode pool, after the descriptors and the quality pass, at most two jobs
— research R3), and measures the focus of a main subject when the suggestions ask for it (rule
6b). New results are announced together, at most every ``RESULT_DELAY_MS``: the window then
re-derives the suggestions, the groups, the sidebar and the frames. Switched off
(``subjects.enabled``), nothing is analysed and ``info`` returns None, so everything behaves as
before the feature (FR-014). Writes go through the window's ordered persist queue.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Sequence
from typing import TYPE_CHECKING, Any

from laica.core import subjects as S
from laica.core.models import Item
from laica.imaging import accelerator
from laica.imaging.decode_pool import subject_batch_task
from laica.imaging.prefetch import Priority, tagged

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow

RESULT_DELAY_MS = 500
SUBJECT_BATCH = 4


class SubjectsController:
    def __init__(self, window: MainWindow) -> None:
        self.w = window
        self.folder: str | None = None
        self.infos: dict[str, S.SubjectInfo] = {}
        self.unreadable: set[str] = set()
        self.focus: dict[str, tuple[str, float]] = {}  # key → (signature, subject focus)
        self._pending: set[str] = set()
        self._batches: dict[str, list[str]] = {}
        self._buffer: list[tuple[str, str, int, bytes]] = []
        self._focus_pending: set[str] = set()
        self.enabled = True
        self.on_changed: Callable[[], None] = lambda: None
        self.reload_settings()
        from PySide6.QtCore import QTimer

        self._result_timer = QTimer()
        self._result_timer.setSingleShot(True)
        self._result_timer.setInterval(RESULT_DELAY_MS)
        self._result_timer.timeout.connect(lambda: self.on_changed())

    # -- settings ------------------------------------------------------------------------------

    def reload_settings(self) -> None:
        self.enabled = self.w.store.get_bool("subjects.enabled")

    # -- loading -------------------------------------------------------------------------------

    def load(self, folder: Any) -> dict[str, Any]:
        """Runs in the folder-open worker thread."""
        store = self.w.store
        return {"subjects": store.load_subjects(folder), "focus": store.load_subject_focus(folder)}

    def folder_loaded(self, folder: str, items: Sequence[Item], data: dict[str, Any] | None) -> None:
        self.folder = folder
        self.reload_settings()
        data = data or {}
        signatures = {it.base_key: it.signature for it in items}
        self.infos = {}
        for key, (sig, version, blob) in data.get("subjects", {}).items():
            if signatures.get(key) == sig and version == S.SUBJECTS_VERSION:
                try:
                    self.infos[key] = S.unpack(blob)
                except (ValueError, IndexError, Exception):  # noqa: BLE001 - a damaged row is analysed again
                    continue
        self.focus = {k: v for k, v in data.get("focus", {}).items() if signatures.get(k) == v[0]}
        self.unreadable = set()
        self._pending.clear()
        self._batches.clear()
        self._buffer.clear()
        self._focus_pending.clear()
        self._result_timer.stop()

    def stop(self) -> None:
        self._result_timer.stop()

    # -- reading -------------------------------------------------------------------------------

    def info(self, key: str) -> S.SubjectInfo | None:
        """The photo's subjects and objects (None: off, or not analysed yet)."""
        return self.infos.get(key) if self.enabled else None

    def analysed(self, key: str) -> bool:
        return self.enabled and (key in self.infos or key in self.unreadable)

    def tokens(self, key: str) -> frozenset[str]:
        info = self.info(key)
        return info.tokens() if info is not None else frozenset()

    def focus_of(self, key: str) -> float | None:
        """The measured focus of the photo's main subject (None: not measured; NaN: no judgement)."""
        it = self.w.model.item(key)
        cached = self.focus.get(key)
        if cached is None or it is None or cached[0] != it.signature:
            return None
        return cached[1]

    @property
    def busy(self) -> bool:
        return bool(self._pending)

    # -- analysing -----------------------------------------------------------------------------

    def start(self) -> None:
        """After the descriptors and the quality pass: analyse the photos without a result."""
        w = self.w
        if w.session is None or not self.enabled or w._shut_down:  # noqa: SLF001
            return
        folder_path, gen = w.session.folder_path, w._generation  # noqa: SLF001
        gpu = accelerator.wants_gpu(w.store.get_setting("ai.accelerator"))
        skip = w.analysis_excluded()  # feature 017: duplicates are not analysed
        todo = [it for it in w.model.items if not it.missing and it.base_key not in self.infos
                and it.base_key not in self.unreadable and it.base_key not in self._pending
                and it.base_key not in skip]
        for start in range(0, len(todo), SUBJECT_BATCH):
            batch = todo[start:start + SUBJECT_BATCH]
            keys = [it.base_key for it in batch]
            self._pending.update(keys)
            self._batches[keys[0]] = keys
            w.jobs.submit(("subjects", keys[0]), Priority.ANALYSIS,
                          tagged(gen, w.analysis_pool.run, subject_batch_task, batch, folder_path, gpu))

    def on_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        keys = self._batches.pop(str(key[1]), [str(key[1])])
        if isinstance(result, Exception):
            self._pending.difference_update(keys)
            self.unreadable.update(keys)
            return
        gen, rows = result
        if gen != self.w._generation:  # noqa: SLF001
            return
        for item_key, sig, blob in rows:
            self._pending.discard(item_key)
            if blob is None:
                self.unreadable.add(item_key)
                continue
            try:
                self.infos[item_key] = S.unpack(blob)
            except Exception:  # noqa: BLE001
                self.unreadable.add(item_key)
                continue
            self._buffer.append((item_key, sig, S.SUBJECTS_VERSION, blob))
        if not self._pending or len(self._buffer) >= 64:
            self.flush()
        if not self._pending:
            self._result_timer.stop()
            self.on_changed()
        elif not self._result_timer.isActive():
            self._result_timer.start()

    def flush(self) -> None:
        rows, self._buffer = self._buffer, []
        session = self.w.session
        if not rows or session is None:
            return
        self.w._persist_queue.submit(self.w.store.save_subjects, session.folder_path, rows)  # noqa: SLF001

    def store_results(self, rows: Sequence[tuple[str, S.SubjectInfo]]) -> None:
        """Results computed elsewhere (tests, tools): kept and saved like analysed ones."""
        for key, info in rows:
            it = self.w.model.item(key)
            if it is None:
                continue
            self.infos[key] = info
            self._buffer.append((key, it.signature, S.SUBJECTS_VERSION, S.pack(info)))
        self.flush()
        self.on_changed()

    # -- subject focus (rule 6b) ---------------------------------------------------------------

    def request_focus(self, key: str) -> None:
        """Measure the main subject itself (higher resolution) before a focus reason is shown."""
        w = self.w
        info = self.info(key)
        it = w.model.item(key)
        if (info is None or not info.clear or info.box is None or it is None or w.session is None
                or key in self._focus_pending):
            return
        from laica.imaging.decode_pool import subject_focus_task

        folder, gen = w.session.folder_path, w._generation  # noqa: SLF001
        box, mask = info.box, info.mask
        self._focus_pending.add(key)
        w.jobs.submit(("subject_focus", key), Priority.BACKGROUND,  # before queued analysis jobs
                      lambda: (gen, w.analysis_pool.run(subject_focus_task, it, folder, box, mask)))

    def on_focus(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        item_key = str(key[1])
        self._focus_pending.discard(item_key)
        if isinstance(result, Exception):
            return
        gen, data = result
        if gen != self.w._generation or data is None:  # noqa: SLF001
            return
        _k, signature, value = data
        self.set_focus(item_key, signature, value)

    def set_focus(self, key: str, signature: str, value: float) -> None:
        self.focus[key] = (signature, float(value))
        session = self.w.session
        if session is not None:
            self.w._persist_queue.submit(self.w.store.save_subject_focus, session.folder_path,  # noqa: SLF001
                                         [(key, signature, float(value))])
        if not self._result_timer.isActive():
            self._result_timer.start()

    # -- texts ---------------------------------------------------------------------------------

    def describe(self, key: str) -> str | None:
        """Sidebar line: "Subject: dog · Objects: dog, 2 × person, bicycle" (None: nothing known)."""
        info = self.info(key)
        if info is None:
            return None
        parts = []
        if info.clear:
            parts.append(f"Subject: {info.subject_name or '(outlined)'}")
        counts = info.counts()
        if counts:
            parts.append("Objects: " + ", ".join(n if c == 1 else f"{c} × {n}" for n, c in counts.items()))
        return " · ".join(parts) if parts else "Nothing recognised"

    def focus_text(self, key: str) -> str | None:
        f = self.focus_of(key)
        if f is None or math.isnan(f):
            return None
        return f"{round(100 * max(0.0, f))} % of a focused edge"
