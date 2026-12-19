"""Image descriptions in the window (feature 010).

The window owns one ``DescriptionsController``. It loads the folder's cached descriptions,
describes the photos that have none (analysis process, last in the analysis lane after faces,
subjects and quality — research R4) in two passes: first the image vectors of all photos (fast;
grouping, search and similar photos need nothing else), then their sentences (slow; group names
and the sidebar). It puts the selected photo first, and runs text searches and
"similar photos" over the folder's ``DescriptionIndex``. New results are announced together, at
most every ``RESULT_DELAY_MS``. Switched off (``descriptions.enabled``) or without intact model
files, nothing is described and LAICA behaves as before the feature (research R9). Writes go
through the window's ordered persist queue.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Hashable, Sequence
from typing import TYPE_CHECKING, Any

from laica.core import text_search as ts
from laica.core.descriptions import (
    MODEL_ID,
    VECTOR_MODEL_ID,
    Description,
    DescriptionIndex,
    Vec,
    clean_caption,
    clean_detail,
    pack,
    unpack,
)
from laica.core.models import Item
from laica.imaging.decode_pool import description_batch_task
from laica.imaging.prefetch import Priority, tagged
from laica.platform import memory

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow

RESULT_DELAY_MS = 500
BATCH = 1  # sentences while the user is active: one photo per job (≈ 3 s)
VECTOR_BATCH = 4  # vectors: photos per job and thread (≈ 0.6 s each on one core: ≈ 2.4 s per job)
IDLE_SHARE = 0.8  # while idle: up to 80 % of the cores, one photo per core, in one job
IDLE_AFTER_S = 3.0  # idle: no key, click or scroll for this long
MEMORY_SHARE = 0.5  # ... and at most half of the memory still available
PHOTO_BYTES = 200_000_000  # memory per photo described at the same time (measured ≈ 180 MB)
VECTOR_PHOTO_BYTES = 50_000_000  # the same for a vector only (preview + CLIP)


def idle_workers(cpus: int | None = None, free: int | None = None, photo_bytes: int = PHOTO_BYTES) -> int:
    """Photos described at once while the user is idle: 80 % of the cores, but no more than
    half of the available memory ``free`` holds (``None``: no memory limit); at least 1."""
    n = max(1, int((cpus if cpus is not None else (os.cpu_count() or 1)) * IDLE_SHARE))
    if free is not None:
        n = min(n, int(free * MEMORY_SHARE) // photo_bytes)
    return max(1, n)


def _models_available() -> bool:
    from laica.imaging import description_models

    return description_models.available()


class DescriptionsController:
    def __init__(self, window: MainWindow) -> None:
        self.w = window
        self.index = DescriptionIndex()
        self.unreadable: set[str] = set()
        self._pending: set[str] = set()  # waiting for their vector (grouping waits for these)
        self._pending_text: set[str] = set()  # waiting for their sentences (second pass)
        self._first: set[str] = set()  # asked for first (the selected photo)
        self._batches: dict[str, list[str]] = {}
        self._queue: list[Item] = []  # waiting for their vector, in gallery order
        self._text_queue: list[Item] = []  # waiting for their sentences, in gallery order
        self._running: str | None = None  # the background job in flight (its key), at most one
        self.last_input = 0.0  # time.monotonic() of the user's last key, click or scroll
        self.cpus: int | None = None  # tests: the number of cores (None: os.cpu_count())
        self.free_memory: Callable[[], int | None] = memory.available_bytes  # tests replace it
        self._buffer: list[tuple[str, str, str, bytes, str, str]] = []
        self.enabled = True
        self.models_ok: bool | None = None  # checked once, lazily
        self.missing_noted = False
        self.on_changed: Callable[[], None] = lambda: None
        # The text encoder (GUI process, worker thread); tests replace it.
        self.text_encoder: Callable[[str], Vec] | None = None
        self._neutral: Vec | None = None
        self.search: ts.Search | None = None  # the active search (data-model.md Search)
        self._search_vec: Vec | None = None
        self.on_search: Callable[[ts.Search | None, str], None] = lambda _s, _msg: None
        self.reload_settings()
        from PySide6.QtCore import QTimer

        self._result_timer = QTimer()
        self._result_timer.setSingleShot(True)
        self._result_timer.setInterval(RESULT_DELAY_MS)
        self._result_timer.timeout.connect(self._changed)

    # -- settings ------------------------------------------------------------------------------

    def reload_settings(self) -> None:
        self.enabled = self.w.store.get_bool("descriptions.enabled")

    def ready(self) -> bool:
        """Switched on and the model files are intact (checked once; a note when they are not)."""
        if not self.enabled:
            return False
        if self.models_ok is None:
            self.models_ok = _models_available()
        if not self.models_ok and not self.missing_noted:
            self.missing_noted = True
            self.w.notify("Describing photos is off: the description models are missing or damaged", 5000)
        return bool(self.models_ok)

    # -- loading -------------------------------------------------------------------------------

    def load(self, folder: Any) -> dict[str, Any]:
        """Runs in the folder-open worker thread."""
        return {"rows": self.w.store.load_descriptions(folder)}

    def folder_loaded(self, items: Sequence[Item], data: dict[str, Any] | None) -> None:
        self.reload_settings()
        rows = (data or {}).get("rows", {})
        signatures = {it.base_key: it.signature for it in items}
        try:
            self.index = DescriptionIndex.from_rows(rows, signatures)
        except ValueError:  # a damaged row: describe the folder again
            self.index = DescriptionIndex()
        self.unreadable = set()
        self._pending.clear()
        self._pending_text.clear()
        self._first.clear()
        self._batches.clear()
        self._queue.clear()
        self._text_queue.clear()
        self._running = None
        self._buffer.clear()
        self._result_timer.stop()
        self.search = None
        self._search_vec = None

    def stop(self) -> None:
        self._result_timer.stop()

    # -- reading -------------------------------------------------------------------------------

    def caption(self, key: str) -> str | None:
        """The photo's sentence (None: off, or not described yet; "" when the model said nothing)."""
        if not self.enabled:
            return None
        return self.index.caption_of(key)

    def detail(self, key: str) -> str | None:
        """The detailed description (None: off or not described; "" when there is none)."""
        if not self.enabled:
            return None
        return self.index.detail_of(key)

    def described(self, key: str) -> bool:
        """The photo has its vector (or cannot be read): what grouping and search need."""
        return key in self.index or key in self.unreadable

    @property
    def busy(self) -> bool:
        return bool(self._pending or self._pending_text)

    def pending_count(self) -> int:
        """Photos still waiting for their vector or their sentences (background-work box)."""
        return len(self._pending | self._pending_text)

    def missing_count(self) -> int:
        return sum(1 for it in self.w.model.items if not it.missing and not self.w.model.is_hidden_frame(it.base_key)
                   and it.base_key not in self.index and it.base_key not in self.unreadable)

    # -- describing ----------------------------------------------------------------------------

    def _todo(self) -> list[Item]:
        model = self.w.model
        skip = self.w.analysis_excluded()  # feature 017: duplicates are not analysed
        return [it for it in model.items if not it.missing and not model.is_hidden_frame(it.base_key)
                and it.base_key not in self.unreadable and it.base_key not in skip
                and (it.base_key not in self.index or not self.index.captioned(it.base_key))]

    def start(self) -> None:
        """After quality: describe the photos without a description (lane order, research R4):
        first every missing vector, then every missing sentence."""
        w = self.w
        if w.session is None or w._shut_down or not self.ready():  # noqa: SLF001
            return
        todo = self._todo()
        vectors = [it for it in todo if it.base_key not in self.index and it.base_key not in self._pending]
        texts = [it for it in todo if it.base_key not in self._pending_text]
        self._queue.extend(vectors)
        self._pending.update(it.base_key for it in vectors)
        self._text_queue.extend(texts)
        self._pending_text.update(it.base_key for it in texts)
        self._pump()

    def note_input(self) -> None:
        self.last_input = time.monotonic()

    def user_idle(self) -> bool:
        return time.monotonic() - self.last_input >= IDLE_AFTER_S

    def workers(self, photo_bytes: int = PHOTO_BYTES) -> int:
        """Threads per background job: one while the user is active, more while idle."""
        return idle_workers(self.cpus, self.free_memory(), photo_bytes) if self.user_idle() else BATCH

    def _pump(self) -> None:
        """One background job at a time; its size is chosen when it is sent (idle or not). The
        vectors of all photos come first (``VECTOR_BATCH`` photos per thread), then the sentences
        (one photo per thread)."""
        if self._running is not None or self.w.session is None:
            return
        self._queue = [it for it in self._queue
                       if it.base_key not in self.index and it.base_key not in self.unreadable]
        if self._queue:
            n = self.workers(VECTOR_PHOTO_BYTES)
            batch, self._queue = self._queue[:n * VECTOR_BATCH], self._queue[n * VECTOR_BATCH:]
            self._running = batch[0].base_key
            self._submit(batch, Priority.ANALYSIS, workers=n, part="vector")
            return
        self._text_queue = [it for it in self._text_queue
                            if it.base_key in self.index and not self.index.captioned(it.base_key)]
        self._pending_text.intersection_update(it.base_key for it in self._text_queue)
        if not self._text_queue:
            return
        n = self.workers()
        batch, self._text_queue = self._text_queue[:n], self._text_queue[n:]
        self._running = batch[0].base_key
        self._submit(batch, Priority.ANALYSIS, workers=n, part="caption")

    def _submit(self, batch: list[Item], priority: Priority, workers: int = 1, part: str = "all") -> None:
        w = self.w
        assert w.session is not None
        folder, gen = w.session.folder_path, w._generation  # noqa: SLF001
        keys = [it.base_key for it in batch]
        if part != "caption":
            self._pending.update(keys)
        self._batches[keys[0]] = keys
        w.jobs.submit(("describe", keys[0]), priority,
                      tagged(gen, w.describe_pool.run, description_batch_task, batch, folder, workers, part))

    def prioritise(self, key: str | None) -> None:
        """The selected photo is described next when it has no description (spec US2 scenario 3):
        everything when it has no vector yet, else its sentences."""
        w = self.w
        if key is None or w.session is None or not self.ready():
            return
        k = key
        it = w.model.item(k)
        if it is None or it.missing or k in self.unreadable or k in self._first or self.index.captioned(k):
            return
        self._first.add(k)
        # ahead of every queued analysis job
        self._submit([it], Priority.BACKGROUND, part="caption" if k in self.index else "all")

    def on_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        keys = self._batches.pop(str(key[1]), [str(key[1])])
        if self._running == str(key[1]):
            self._running = None
        try:
            self._take(keys, result)
        finally:
            self._pump()

    def _take(self, keys: list[str], result: Any) -> None:
        vectors = len(self.index) + len(self.unreadable)
        self._read(keys, result)
        if len(self.index) + len(self.unreadable) != vectors and self._completes_a_day(keys):
            self.w.request_regroup()  # feature 011, rule 4c: a day is refined once fully described

    def _completes_a_day(self, keys: Sequence[str]) -> bool:
        """True when nothing is pending, or when every photo of a day of ``keys`` is described now
        (research C5: regroup only when it can change something)."""
        if not self._pending:
            return True
        model = self.w.model
        days = {it.capture_time.date() for k in keys
                if (it := model.item(k)) is not None and it.capture_time is not None}
        for it in model.items:
            if not days:
                break
            if (it.capture_time is not None and it.capture_time.date() in days and not it.missing
                    and not self.described(it.base_key)):
                days.discard(it.capture_time.date())
        return bool(days)

    def _read(self, keys: list[str], result: Any) -> None:
        if isinstance(result, Exception):
            self._pending.difference_update(keys)
            self.unreadable.update(k for k in keys if k not in self.index)
            for k in keys:  # a photo with a vector whose sentences failed: no sentence
                if k in self.index and not self.index.captioned(k):
                    self.index.set_caption(k, "", "")
            self._pending_text.difference_update(keys)
            return
        gen, rows = result
        if gen != self.w._generation:  # noqa: SLF001
            return
        new: list[Description] = []
        got: set[str] = set()
        for item_key, sig, blob, caption, detail in rows:
            self._pending.discard(item_key)
            if caption is not None or blob is None:
                self._pending_text.discard(item_key)
            vec = self.index.vector_of(item_key)
            if vec is None:  # first result for this photo: it needs a vector
                if blob is None:
                    self.unreadable.add(item_key)
                    continue
                try:
                    vec = unpack(blob)
                except ValueError:
                    self.unreadable.add(item_key)
                    continue
                if caption is None:  # first pass: the vector only, sentences follow
                    new.append(Description(item_key, sig, vec, None))
                    self._buffer.append((item_key, sig, VECTOR_MODEL_ID, blob, "", ""))
                    got.add(item_key)
                    continue
            elif self.index.captioned(item_key) or caption is None and blob is not None:
                continue  # described twice (asked first while queued): the first result counts
            elif caption is None:  # its sentences failed: none this time (not saved: tried again)
                self.index.set_caption(item_key, "", "")
                continue
            text, more = clean_caption(caption or ""), clean_detail(detail or "")
            if item_key in self.index:
                self.index.set_caption(item_key, text, more)
            else:
                new.append(Description(item_key, sig, vec, text, more))
            self._buffer.append((item_key, sig, MODEL_ID, pack(vec), text, more))
            got.add(item_key)
        self.index.add(new)
        if not self.busy or len(self._buffer) >= 32:
            self.flush()
        if got & self._first or not self.busy:
            self._result_timer.stop()
            self._changed()  # the selected photo's sentence at once
        elif not self._result_timer.isActive():
            self._result_timer.start()

    def flush(self) -> None:
        rows, self._buffer = self._buffer, []
        session = self.w.session
        if not rows or session is None:
            return
        self.w._persist_queue.submit(self.w.store.save_descriptions, session.folder_path, rows)  # noqa: SLF001

    def store_results(self, rows: Sequence[tuple[str, Vec, str] | tuple[str, Vec, str, str]]) -> None:
        """Results computed elsewhere (tests, tools): ``(key, vector, caption[, detail])``, kept and
        saved like described ones."""
        new: list[Description] = []
        for key, vector, caption, *rest in rows:
            it = self.w.model.item(key)
            if it is None:
                continue
            detail = str(rest[0]) if rest else ""
            new.append(Description(key, it.signature, vector, caption, detail))
            self._buffer.append((key, it.signature, MODEL_ID, pack(vector), caption, detail))
        self.index.add(new)
        self.flush()
        self._changed()

    def _changed(self) -> None:
        self.on_changed()
        if self.search is not None:
            self._rerun()

    # -- searching (US1, US4) ------------------------------------------------------------------

    def _encode(self, text: str) -> Vec:
        if self.text_encoder is None:
            from laica.imaging import description_models

            self.text_encoder = description_models.text_vector
        return self.text_encoder(text)

    def _order(self) -> dict[str, int]:
        return ts.gallery_order(self.w.model.keys())

    def search_text(self, query: str) -> None:
        """Text search for ``query`` (contracts/search-and-names.md); the result arrives through
        ``on_search``. The text vector is computed on a worker thread."""
        query = " ".join(query.split())
        if not query:
            return
        if not self.enabled:
            self.on_search(None, "Describing photos is off (Settings)")
            return
        if not self.ready():
            return
        w = self.w
        gen = w._generation  # noqa: SLF001

        def encode() -> tuple[int, str, Vec, Vec]:
            if self._neutral is None:
                self._neutral = self._encode(ts.NEUTRAL_PROMPT)
            return gen, query, self._encode(ts.prompt_for(query)), self._neutral

        w.jobs.submit(("describe_text", query), Priority.VIEWER_CURRENT, encode)

    def on_text_vector(self, key: Hashable, result: Any) -> None:
        if isinstance(result, Exception):
            self.on_search(None, "Search failed: the description model could not run")
            return
        gen, query, vec, neutral = result
        if gen != self.w._generation:  # noqa: SLF001
            return
        found = ts.text_matches(self.index, vec, neutral, query, self._order(), self.missing_count())
        if not found.matches:
            self.on_search(None, f"No photos match “{query}”")
            return
        self._search_vec = vec
        self.search = found
        self.on_search(found, "")

    def search_similar(self, key: str | None) -> None:
        if key is None:
            return
        if not self.enabled:
            self.on_search(None, "Describing photos is off (Settings)")
            return
        found = ts.similar_matches(self.index, key, self._order(), self.missing_count())
        if found is None:
            self.on_search(None, "This photo is not described yet")
            return
        self._search_vec = None
        self.search = found
        self.on_search(found, "")

    def _rerun(self) -> None:
        """New descriptions while a search is shown: the same search over the larger index."""
        s = self.search
        if s is None:
            return
        if s.kind is ts.SearchKind.TEXT and self._search_vec is not None and self._neutral is not None:
            found = ts.text_matches(self.index, self._search_vec, self._neutral, s.query, self._order(),
                                    self.missing_count())
        else:
            found = ts.similar_matches(self.index, s.query, self._order(), self.missing_count()) or s
        if found.keys != s.keys or found.pending != s.pending:
            self.search = found
            self.on_search(found, "")

    def clear_search(self) -> None:
        self.search = None
        self._search_vec = None
