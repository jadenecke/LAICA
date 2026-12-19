"""Exact duplicates in the open folder (feature 015, contracts/duplicates.md).

After the descriptors exist, the candidates come from file sizes and the thumbnails' colour grids
(no file is read); only their files are hashed, in the background at analysis priority, and the
hashes are kept in the catalog by file signature. The duplicate sets give ``copy → original``,
which the suggestions show as "Duplicate — same picture as …".
"""

from __future__ import annotations

from collections.abc import Hashable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from laica.core import duplicates
from laica.core.models import Item
from laica.imaging.decode_pool import content_hash_task
from laica.imaging.prefetch import Priority, tagged

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow

BATCH = 4  # photos per job: whole files are read, keep each job short


class DuplicatesController:
    def __init__(self, window: MainWindow) -> None:
        self.w = window
        self.hashes: dict[tuple[str, str], str] = {}  # (item key, kind) → content hash
        self._signature: dict[str, str] = {}  # item key → the signature its hashes belong to
        self._pending: set[str] = set()
        self._batches: dict[str, list[str]] = {}
        self._buffer: list[tuple[str, str, str, str]] = []
        self._tried: set[tuple[str, str]] = set()  # (key, signature) already hashed this session
        self.copy_of: dict[str, str] = {}
        # Feature 017: the check is complete once the descriptors exist, the candidates were
        # looked for after the metadata pass, and nothing is hashing.
        self.grid_ready = False
        self._checked = False

    # -- folder ----------------------------------------------------------------------------

    def load(self, folder: Path) -> dict[tuple[str, str], tuple[str, str]]:
        """Runs in the folder-open worker thread."""
        return self.w.store.load_content_hashes(folder)

    def folder_loaded(self, items: Sequence[Item], rows: dict[tuple[str, str], tuple[str, str]] | None) -> None:
        signatures = {it.base_key: it.signature for it in items}
        self.hashes, self._signature = {}, {}
        for (key, kind), (sig, h) in (rows or {}).items():
            if signatures.get(key) == sig:
                self.hashes[(key, kind)] = h
                self._signature[key] = sig
        self._pending.clear()
        self._batches.clear()
        self._buffer.clear()
        self._tried = {(k, s) for k, s in self._signature.items()}
        self.copy_of = {}
        self.grid_ready = False
        self._checked = False

    def pending_count(self) -> int:
        return len(self._pending)

    @property
    def done(self) -> bool:
        """Feature 017: every candidate is checked (the other analyses may start)."""
        return self.grid_ready and self._checked and not self._pending

    def descriptors_done(self) -> None:
        """All descriptors exist: the colour-grid candidates are complete."""
        self.grid_ready = True
        self.update()

    # -- work ------------------------------------------------------------------------------

    def update(self) -> None:
        """Find candidates (cheap), hash the ones not known yet, and refresh the duplicates."""
        w = self.w
        if w.session is None or not w.metadata_settled:
            return
        items = [it for it in w.model.items if not it.missing]
        cands = duplicates.candidates(items, w.descriptors)
        self._checked = True
        by_key = {it.base_key: it for it in items}
        todo = [by_key[k] for s in cands for k in s
                if k in by_key and k not in self._pending and (k, by_key[k].signature) not in self._tried]
        folder, gen = w.session.folder_path, w._generation  # noqa: SLF001
        for start in range(0, len(todo), BATCH):
            batch = todo[start:start + BATCH]
            keys = [it.base_key for it in batch]
            self._pending.update(keys)
            self._batches[keys[0]] = keys
            w.jobs.submit(("dups", keys[0]), Priority.ANALYSIS,
                          tagged(gen, w.decode_pool.run, content_hash_task, batch, folder))
        self._refresh(cands, by_key)
        if self.done:
            w.duplicates_settled()

    def on_result(self, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        keys = self._batches.pop(str(key[1]), [str(key[1])])
        self._pending.difference_update(keys)
        if isinstance(result, Exception):
            return
        gen, rows = result
        if gen != self.w._generation or self.w.session is None:  # noqa: SLF001
            return
        for item_key, sig, kind, h in rows:
            self._tried.add((item_key, sig))
            if h is None:
                continue
            self.hashes[(item_key, kind)] = h
            self._signature[item_key] = sig
            self._buffer.append((item_key, sig, kind, h))
        for k in keys:  # a photo without readable files is tried once per signature
            it = self.w.model.item(k)
            if it is not None:
                self._tried.add((k, it.signature))
        if not self._pending:
            self.flush()
            self.update()

    def flush(self) -> None:
        rows, self._buffer = self._buffer, []
        w = self.w
        if rows and w.session is not None and not w.store.read_only:
            w._persist_queue.submit(w.store.save_content_hashes, w.session.folder_path, rows)  # noqa: SLF001

    def _refresh(self, cands: list[list[str]], by_key: dict[str, Item]) -> None:
        hashes = {k: h for k, h in self.hashes.items()
                  if k[0] in by_key and self._signature.get(k[0]) == by_key[k[0]].signature}
        copy_of = duplicates.copies(duplicates.duplicate_sets(cands, hashes), by_key)
        if copy_of != self.copy_of:
            self.copy_of = copy_of
            self.w.rejects.copy_of = copy_of
            self.w.rejects.recompute()
            self.w.exclusions_changed()  # feature 017: a photo that is no copy any more is analysed
