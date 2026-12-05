"""The large view, zoom, full RAW processing and the sharpness mask — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

from collections.abc import Hashable
from typing import TYPE_CHECKING, Any

from PySide6.QtGui import (
    QColor,
    QImage,
)

from laica.core.models import (
    DevelopState,
    Mark,
    PreviewState,
)
from laica.core.navigation import find_unmarked
from laica.imaging.prefetch import PREVIEW_EDGE_SCREEN, Priority
from laica.imaging.raw_develop import DevelopResult, RawDeveloper
from laica.imaging.thumbnail_cache import THUMB_EDGE
from laica.ui import theme
from laica.ui.loupe_view import (
    QUALITY_DEVELOPED,
    QUALITY_FULL,
    QUALITY_SCREEN,
    QUALITY_THUMB,
)
from laica.ui.qt_util import pil_to_qimage
from laica.ui.shortcuts import chord
from laica.ui.window.common import (
    GALLERY_PAGE,
    LOUPE_PAGE,
)

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow


class ViewerMixin:
    # -- large view (US3) ------------------------------------------------------------------

    def toggle_loupe(self: MainWindow) -> None:
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.close_loupe()
            return
        if self.registry.last_chord == chord("Enter"):  # Enter on a closed stack opens it (FR-009)
            st = self.current_stack()
            if st is not None and st.id not in self.model.open_stacks:
                self.open_stack(st)
                return
        self.open_loupe()

    def open_loupe(self: MainWindow) -> None:
        key = self.gallery.list.current_key()
        if key is None or self.session is None:
            return
        self._loupe_row = self.proxy.row_of(key) or 0
        self.stack.setCurrentIndex(LOUPE_PAGE)
        self.loupe.setFocus()
        self.show_in_loupe(key)

    def close_loupe(self: MainWindow) -> None:
        if self.stack.currentIndex() != LOUPE_PAGE:
            return
        self._cancel_develop()
        key = self.loupe.key
        self.previews.set_viewer(None, False)
        self.jobs.cancel_where(lambda k: isinstance(k, tuple) and k[0] == "preview" and k[2] != THUMB_EDGE)
        self.stack.setCurrentIndex(GALLERY_PAGE)
        if self.proxy.active:
            self.proxy.refilter()
        row = self.proxy.row_of(key) if key else None
        if row is None:
            row = min(self._loupe_row, self.proxy.rowCount() - 1)
        if row is not None and row >= 0:
            self.gallery.list.select_row(row)
        self.update_sidebar_view()
        self.update_photo_info()
        self.gallery.list.setFocus()

    def loupe_step(self: MainWindow, delta: int) -> None:
        if self.stack.currentIndex() != LOUPE_PAGE or self.proxy.rowCount() == 0:
            return
        cur = self.loupe.key
        row = self.proxy.row_of(cur) if cur else None
        if row is None:  # the current item was filtered out (e.g. just marked)
            row = self._loupe_row - (1 if delta > 0 else 0)
        new = max(0, min(self.proxy.rowCount() - 1, row + delta))
        key = self.proxy.key_at(new)
        if key is not None and (key != cur or row != new):
            self._loupe_row = new
            self.show_in_loupe(key)

    def jump_unmarked(self: MainWindow, direction: int) -> None:
        """Next / previous photo without a mark, within the filter, wrapping (FR-020, FR-021)."""
        if self.session is None or self.proxy.rowCount() == 0:
            return
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        start = self.proxy.row_of(current) if current else None
        marks = []
        for row in range(self.proxy.rowCount()):
            it = self.model.item(self.proxy.key_at(row) or "")
            marks.append(it.mark if it is not None else Mark.KEEP)
        row = find_unmarked(marks, -1 if start is None else start, 1 if direction > 0 else -1)
        if row is None or row == start:
            self.notify("No unmarked photos left" + (" in this filter" if self.proxy.active else ""), 3000)
            return
        if in_loupe:
            key = self.proxy.key_at(row)
            if key is not None:
                self._loupe_row = row
                self.show_in_loupe(key)
        else:
            self.gallery.list.select_row(row)

    def loupe_jump(self: MainWindow, row: int) -> None:
        if self.proxy.rowCount() == 0:
            return
        row = self.proxy.rowCount() - 1 if row < 0 else row
        key = self.proxy.key_at(row)
        if key is not None:
            self._loupe_row = row
            self.show_in_loupe(key)

    def show_in_loupe(self: MainWindow, key: str) -> None:
        it = self.model.item(key)
        if it is None:
            return
        if self.loupe.key != key:
            self._cancel_develop()
        img, quality, full_flag = self._best_loupe_image(key)
        self.loupe.show_item(it, img, quality)
        if quality == QUALITY_FULL:
            self.loupe.offer_image(key, img, QUALITY_FULL, full_flag)  # type: ignore[arg-type]
        if it.preview_state in (PreviewState.ERROR, PreviewState.NO_PREVIEW) and img is None:
            self.loupe.set_message("No preview in this RAW file" if it.preview_state is PreviewState.NO_PREVIEW
                                   else "This file cannot be read")
        self._last_zoomed = self.loupe.zoomed
        self._prefetch_viewer()
        self._maybe_develop()
        self.update_sidebar_view()
        self.update_photo_info()

    def _best_loupe_image(self: MainWindow, key: str) -> tuple[QImage | None, int, bool | None]:
        if self.loupe.zoomed and key in self.full_cache:
            img, flag = self.full_cache[key]
            return img, QUALITY_FULL, flag
        screen = self.screen_cache.get(key)
        if screen is not None:
            return screen[0], QUALITY_SCREEN, None
        thumb = self.model.thumbs.get(key)
        if thumb is not None:
            return thumb, QUALITY_THUMB, None
        return None, 0, None

    def _neighbour_keys(self: MainWindow, radius: int) -> list[str]:
        cur = self.loupe.key
        row = self.proxy.row_of(cur) if cur else None
        if row is None:
            return []
        keys = []
        for d in range(1, radius + 1):
            for r in (row + d, row - d):
                k = self.proxy.key_at(r) if 0 <= r < self.proxy.rowCount() else None
                if k:
                    keys.append(k)
        return keys

    def _prefetch_viewer(self: MainWindow) -> None:
        """Current item and ±2 at screen size; when zoomed, current ±1 also at full size (R6)."""
        cur = self.loupe.key
        if cur is None:
            return
        zoomed = self.loupe.zoomed
        self.previews.set_viewer(cur, zoomed)
        wanted: set[tuple[str, int | None]] = set()

        def want(key: str, edge: int | None, prio: Priority) -> None:
            wanted.add((key, edge))
            have = (key in self.full_cache) if edge is None else (key in self.screen_cache)
            if not have:
                self.previews.request(key, edge, prio)

        want(cur, PREVIEW_EDGE_SCREEN, Priority.VIEWER_CURRENT)
        if self.loupe.show_mask:  # feature 006: the mask of the photo and its neighbours
            for i, k in enumerate([cur, *self._neighbour_keys(2)]):
                self._request_mask(k, Priority.VIEWER_CURRENT if i == 0 else Priority.VIEWER_NEIGHBOUR)
        if zoomed:
            want(cur, None, Priority.VIEWER_CURRENT)
        near = self._neighbour_keys(2)
        for k in near:
            want(k, PREVIEW_EDGE_SCREEN, Priority.VIEWER_NEIGHBOUR)
        if zoomed:
            for k in near[:2]:
                want(k, None, Priority.VIEWER_NEIGHBOUR)
        self.jobs.cancel_where(
            lambda k: isinstance(k, tuple) and k[0] == "preview" and k[2] != THUMB_EDGE
            and (k[1], k[2]) not in wanted
        )

    def on_preview_loaded(self: MainWindow, key: str, max_edge: int | None, state: PreviewState,
                          img: QImage | None, info: object) -> None:
        if img is not None and self.compare.session is not None:
            quality = QUALITY_THUMB if max_edge == THUMB_EDGE else QUALITY_FULL if max_edge is None else QUALITY_SCREEN
            self.compare.offer_image(key, img, quality)
        is_full = bool(getattr(info, "is_full_resolution", True))
        if img is None:
            if key == self.loupe.key and self.loupe.image is None:
                self.loupe.set_message("No preview in this RAW file" if state is PreviewState.NO_PREVIEW
                                       else "This file cannot be read")
                self._maybe_develop(no_preview=True)
            return
        if max_edge == THUMB_EDGE:
            if key == self.loupe.key:
                self.loupe.offer_image(key, img, QUALITY_THUMB)
            return
        if max_edge is None:
            self.full_cache[key] = (img, is_full)
            self.full_cache.move_to_end(key)
            while len(self.full_cache) > 3:
                oldest = next(iter(self.full_cache))
                if oldest == self.loupe.key and len(self.full_cache) > 1:
                    self.full_cache.move_to_end(oldest)
                    oldest = next(iter(self.full_cache))
                self.full_cache.pop(oldest)
            if key == self.loupe.key and self.loupe.zoomed:
                self.loupe.offer_image(key, img, QUALITY_FULL, is_full)
                self._maybe_develop()
            if self._desc_deferred and not self._viewer_waiting():
                self._resume_analysis()
            return
        self.screen_cache.put(key, (img, is_full))
        if key == self.loupe.key:
            self.loupe.offer_image(key, img, QUALITY_SCREEN)
        if self._desc_deferred and not self._viewer_waiting():
            self._resume_analysis()

    # -- zoom ----------------------------------------------------------------------------

    def zoom_toggle(self: MainWindow) -> None:
        self.loupe.toggle_zoom()

    def zoom_step(self: MainWindow, direction: int) -> None:
        self.loupe.step_zoom(direction)

    def _on_loupe_zoom_changed(self: MainWindow) -> None:
        """Keys, wheel and gestures: switch sources when entering or leaving zoom at once; full
        RAW processing only once zooming pauses."""
        self.update_sidebar_view()
        if self.loupe.zoomed != self._last_zoomed:
            self._last_zoomed = self.loupe.zoomed
            self._after_zoom()
        if self.loupe.zoomed:
            self._develop_timer.start()

    def _after_zoom(self: MainWindow) -> None:
        key = self.loupe.key
        if key is None:
            return
        if self.loupe.zoomed and key in self.full_cache:
            img, flag = self.full_cache[key]
            self.loupe.offer_image(key, img, QUALITY_FULL, flag)
        self._prefetch_viewer()

    # -- optional full RAW processing (FR-010d) --------------------------------------------

    @property
    def raw_developer(self: MainWindow) -> RawDeveloper:
        if self._raw_dev is None:
            self._raw_dev = RawDeveloper()
        return self._raw_dev

    def _maybe_develop(self: MainWindow, no_preview: bool = False) -> None:
        if self._shut_down:
            return
        it = self.model.item(self.loupe.key) if self.loupe.key else None
        if it is None or self.session is None or not it.raw_files or it.missing:
            return
        if not self.store.get_bool("full_raw_zoom"):
            return
        if self.loupe.state.develop_state in (DevelopState.RUNNING, DevelopState.READY):
            return
        needs = no_preview or (
            self.loupe.zoomed and self.loupe.full_preview_known and not self.loupe.state.source_is_full_resolution
            and self.loupe.needs_more_pixels()
        )
        if not needs:
            return
        key = it.base_key
        self.loupe.set_develop_state(DevelopState.RUNNING)
        path = self.session.folder_path / it.raw_files[0].name
        self.raw_developer.request(key, path, lambda res: self.bridge.post(self._on_developed, res))

    def _on_developed(self: MainWindow, res: DevelopResult) -> None:
        if res.key != self.loupe.key:
            return
        if res.image is None:
            self.loupe.set_develop_state(DevelopState.FAILED)
            return
        self.loupe.offer_image(res.key, pil_to_qimage(res.image), QUALITY_DEVELOPED, True)

    def _cancel_develop(self: MainWindow) -> None:
        if self._raw_dev is not None and self._raw_dev.busy:
            self._raw_dev.cancel()
        if self.loupe.state.develop_state is DevelopState.RUNNING:
            self.loupe.set_develop_state(DevelopState.IDLE)

    # -- sharpness mask (feature 006 US6, research R12) ---------------------------------------

    def toggle_sharpness_mask(self: MainWindow) -> None:
        """Shift+S in the large view / comparison: the sharp areas as a coloured overlay."""
        on = not self.loupe.show_mask
        self.store.set_setting("view.sharpness_mask", "true" if on else "false")
        self._set_mask_shown(on)
        self.notify("Sharpness mask on" if on else "Sharpness mask off", 1500)

    def _set_mask_shown(self: MainWindow, on: bool) -> None:
        self.loupe.show_mask = on
        self.compare.show_mask = on
        if on:
            if self.stack.currentIndex() == LOUPE_PAGE and self.loupe.key:
                self._prefetch_viewer()
            for k in self.compare.shown_keys():
                self._request_mask(k, Priority.VIEWER_CURRENT)
        self.loupe.update()
        self.compare.update()

    def _request_mask(self: MainWindow, key: str, prio: Priority) -> None:
        it = self.model.item(key)
        if it is None or it.missing or self.session is None or key in self._mask_pending:
            return
        cached = self._mask_cache.get(key)
        if cached is not None and cached.text("signature") == it.signature:
            return
        from laica.core.quality import QUALITY_EDGE
        from laica.imaging.decode_pool import sharpness_mask_task

        folder, gen = self.session.folder_path, self._generation
        self._mask_pending.add(key)
        self.jobs.submit(("mask", key), prio,
                         lambda it=it: (gen, self.decode_pool.run(sharpness_mask_task, it, folder, QUALITY_EDGE)))

    def _on_mask_result(self: MainWindow, key: Hashable, result: Any) -> None:
        import zlib

        import numpy as np

        assert isinstance(key, tuple)
        item_key = str(key[1])
        self._mask_pending.discard(item_key)
        if isinstance(result, Exception) or result is None:
            return
        gen, data = result
        if gen != self._generation or data is None:
            return
        _k, signature, w, h, blob = data
        alpha = np.frombuffer(zlib.decompress(blob), dtype=np.uint8).reshape(h, w)
        colour = QColor(theme.MASK_CONTRAST if self.store.get_setting("view.sharpness_mask_colour") == "contrast"
                        else theme.MASK_ACCENT)
        bgra = np.empty((h, w, 4), dtype=np.uint8)
        bgra[..., 0], bgra[..., 1], bgra[..., 2] = colour.blue(), colour.green(), colour.red()
        bgra[..., 3] = (alpha.astype(np.uint16) * 115 // 255).astype(np.uint8)  # ~45 % at full sharpness
        img = QImage(bgra.data, w, h, 4 * w, QImage.Format.Format_ARGB32).copy()
        img.setText("signature", signature)
        img.setText("empty", "1" if float(alpha.mean()) < 1.0 else "0")
        self._mask_cache[item_key] = img
        self._mask_cache.move_to_end(item_key)
        while len(self._mask_cache) > 8:  # current ± 2, comparison cells (research R12)
            self._mask_cache.popitem(last=False)
        if self.loupe.key == item_key:
            self.loupe.update()
        if item_key in self.compare.shown_keys():
            self.compare.update()

    def _mask_image(self: MainWindow, key: str) -> QImage | None:
        img = self._mask_cache.get(key)
        it = self.model.item(key)
        if img is not None and it is not None and img.text("signature") == it.signature:
            return img
        if self.loupe.show_mask or self.compare.show_mask:
            self._request_mask(key, Priority.VIEWER_CURRENT)
        return None

    def _mask_note(self: MainWindow, key: str) -> str | None:
        img = self._mask_image(key)
        if img is None:
            return "Sharpness mask …"
        return "No sharp areas found" if img.text("empty") == "1" else None

    def suggestion_settings_changed(self: MainWindow) -> None:
        """Level, reasons or near-duplicates changed in the settings: at once, no new analysis
        (FR-018); switching on from "off" measures the photos not measured yet."""
        self._mask_cache.clear()  # the colour may have changed
        self.rejects.reload_settings()
        self.rejects.recompute()
        self.rejects.start()
        self.loupe.update()
        self.compare.update()

    def toggle_suggested_filter(self: MainWindow) -> None:
        """Alt+B: only the "Suggested to remove" section."""
        on = not self.proxy.suggested_only
        self._apply_filter(lambda: self.proxy.set_suggested_only(on))

    def shutdown(self: MainWindow) -> None:
        """Persist view state and stop background work (idempotent)."""
        if self._shut_down:
            return
        self._shut_down = True
        self._generation += 1  # late worker results are ignored from now on
        self.bridge.closed = True
        self._save_view_timer.stop()
        self._develop_timer.stop()
        self._exposure_timer.stop()
        self._regroup_timer.stop()
        self._desc_defer_timer.stop()
        self._task_timer.stop()
        self.subjects.stop()
        self.rejects._result_timer.stop()  # noqa: SLF001
        self._flush_descriptors()
        self.rejects.flush()
        self.subjects.flush()
        self._persist_queue.shutdown(wait=True)  # a suggestion still being saved finishes first
        self.gallery.flush_pending_save()
        self.flush_metadata(background=False)
        self._save_view_state()
        self.watcher.shutdown()
        self.jobs.shutdown()
        if self._raw_dev is not None:
            self._raw_dev.shutdown()
        self.people.store.close()
