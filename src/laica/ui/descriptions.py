"""Image descriptions in the window (feature 010).

The window owns one ``DescriptionsController``. It loads the folder's cached descriptions,
describes the photos that have none (analysis process, last in the analysis lane after faces,
subjects and quality — research R4), puts the selected photo first, and runs text searches and
"similar photos" over the folder's ``DescriptionIndex``. New results are announced together, at
most every ``RESULT_DELAY_MS``. Switched off (``descriptions.enabled``) or without intact model
files, nothing is described and LAICA behaves as before the feature (research R9). Writes go
through the window's ordered persist queue.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from typing import TYPE_CHECKING, Any

from laica.core import text_search as ts
from laica.core.descriptions import (
    MODEL_ID,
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

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow

RESULT_DELAY_MS = 500
BATCH = 1  # ≈ 1.5 s per job: the selected photo waits at most one job (≤ 3 s, SC-003)


def _models_available() -> bool:
    from laica.imaging import description_models

    return description_models.available()


class DescriptionsController:
    def __init__(self, window: MainWindow) -> None:
        self.w = window
        self.index = DescriptionIndex()
        self.unreadable: set[str] = set()
        self._pending: set[str] = set()
        self._first: set[str] = set()  # asked for first (the selected photo)
        self._batches: dict[str, list[str]] = {}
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
        self._first.clear()
        self._batches.clear()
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
        return key in self.index or key in self.unreadable

    @property
    def busy(self) -> bool:
        return bool(self._pending)

    def missing_count(self) -> int:
        return sum(1 for it in self.w.model.items if not it.missing and not self.w.model.is_hidden_frame(it.base_key)
                   and it.base_key not in self.index and it.base_key not in self.unreadable)

    # -- describing ----------------------------------------------------------------------------

    def _todo(self) -> list[Item]:
        model = self.w.model
        return [it for it in model.items if not it.missing and not model.is_hidden_frame(it.base_key)
                and it.base_key not in self.index and it.base_key not in self.unreadable
                and it.base_key not in self._pending]

    def start(self) -> None:
        """After quality: describe the photos without a description (lane order, research R4)."""
        w = self.w
        if w.session is None or w._shut_down or not self.ready():  # noqa: SLF001
            return
        todo = self._todo()
        for i in range(0, len(todo), BATCH):
            self._submit(todo[i:i + BATCH], Priority.ANALYSIS)

    def _submit(self, batch: list[Item], priority: Priority) -> None:
        w = self.w
        assert w.session is not None
        folder, gen = w.session.folder_path, w._generation  # noqa: SLF001
        keys = [it.base_key for it in batch]
        self._pending.update(keys)
        self._batches[keys[0]] = keys
        w.jobs.submit(("describe", keys[0]), priority,
                      tagged(gen, w.analysis_pool.run, description_batch_task, batch, folder))

    def prioritise(self, key: str | None) -> None:
        """The selected photo is described next when it has no description (spec US2 scenario 3)."""
        w = self.w
        if key is None or w.session is None or not self.ready():
            return
        k = key
        it = w.model.item(k)
        if it is None or it.missing or k in self.index or k in self.unreadable or k in self._first:
            return
        self._first.add(k)
        self._submit([it], Priority.BACKGROUND)  # ahead of every queued analysis job

    def on_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        keys = self._batches.pop(str(key[1]), [str(key[1])])
        if isinstance(result, Exception):
            self._pending.difference_update(keys)
            self.unreadable.update(k for k in keys if k not in self.index)
            return
        gen, rows = result
        if gen != self.w._generation:  # noqa: SLF001
            return
        new: list[Description] = []
        for item_key, sig, blob, caption, detail in rows:
            self._pending.discard(item_key)
            if item_key in self.index:
                continue  # described twice (asked first while queued): the first result counts
            if blob is None:
                self.unreadable.add(item_key)
                continue
            text, more = clean_caption(caption), clean_detail(detail)
            try:
                new.append(Description(item_key, sig, unpack(blob), text, more))
            except ValueError:
                self.unreadable.add(item_key)
                continue
            self._buffer.append((item_key, sig, MODEL_ID, blob, text, more))
        self.index.add(new)
        if not self._pending or len(self._buffer) >= 32:
            self.flush()
        if any(d.key in self._first for d in new) or not self._pending:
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
