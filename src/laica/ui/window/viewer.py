"""The large view, zoom, full RAW processing and the sharpness mask — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import replace
from typing import Any

from PySide6.QtGui import (
    QColor,
    QImage,
)

from laica.core import edits as edits_mod
from laica.core.models import (
    DevelopState,
    EditChange,
    Mark,
    PhotoEdit,
    PreviewState,
)
from laica.core.navigation import find_unmarked
from laica.imaging.prefetch import PREVIEW_EDGE_SCREEN, Priority, tagged
from laica.imaging.raw_develop import DevelopResult, RawDeveloper
from laica.imaging.thumbnail_cache import THUMB_EDGE
from laica.ui import theme
from laica.ui.crop_tool import CropSession
from laica.ui.loupe_view import (
    QUALITY_DEVELOPED,
    QUALITY_FULL,
    QUALITY_SCREEN,
    QUALITY_THUMB,
)
from laica.ui.qt_util import pil_to_qimage
from laica.ui.shortcuts import chord
from laica.ui.window.base import WindowBase
from laica.ui.window.common import (
    COMPARE_PAGE,
    GALLERY_PAGE,
    LOUPE_PAGE,
)


class ViewerMixin(WindowBase):
    # -- large view (US3) ------------------------------------------------------------------

    def toggle_loupe(self) -> None:
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.close_loupe()
            return
        if self.registry.last_chord == chord("Enter"):  # Enter on a closed stack opens it (FR-009)
            st = self.current_stack()
            if st is not None and st.id not in self.model.open_stacks:
                self.open_stack(st)
                return
        self.open_loupe()

    def open_loupe(self) -> None:
        key = self.gallery.list.current_key()
        if key is None or self.session is None:
            return
        self._loupe_row = self.proxy.row_of(key) or 0
        self.stack.setCurrentIndex(LOUPE_PAGE)
        self.loupe.setFocus()
        self.show_in_loupe(key)

    def close_loupe(self) -> None:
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

    def loupe_step(self, delta: int) -> None:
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

    def jump_unmarked(self, direction: int) -> None:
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
        found = find_unmarked(marks, -1 if start is None else start, 1 if direction > 0 else -1)
        if found is None or found == start:
            self.notify("No unmarked photos left" + (" in this filter" if self.proxy.active else ""), 3000)
            return
        if in_loupe:
            key = self.proxy.key_at(found)
            if key is not None:
                self._loupe_row = found
                self.show_in_loupe(key)
        else:
            self.gallery.list.select_row(found)

    def loupe_jump(self, row: int) -> None:
        if self.proxy.rowCount() == 0:
            return
        row = self.proxy.rowCount() - 1 if row < 0 else row
        key = self.proxy.key_at(row)
        if key is not None:
            self._loupe_row = row
            self.show_in_loupe(key)

    def show_in_loupe(self, key: str) -> None:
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

    def _best_loupe_image(self, key: str) -> tuple[QImage | None, int, bool | None]:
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

    def _neighbour_keys(self, radius: int) -> list[str]:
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

    def _prefetch_viewer(self) -> None:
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

    def on_preview_loaded(self, key: str, max_edge: int | None, state: PreviewState,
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

    def zoom_toggle(self) -> None:
        self.loupe.toggle_zoom()

    def zoom_step(self, direction: int) -> None:
        self.loupe.step_zoom(direction)

    def _on_loupe_zoom_changed(self) -> None:
        """Keys, wheel and gestures: switch sources when entering or leaving zoom at once; full
        RAW processing only once zooming pauses."""
        self.update_sidebar_view()
        if self.loupe.zoomed != self._last_zoomed:
            self._last_zoomed = self.loupe.zoomed
            self._after_zoom()
        if self.loupe.zoomed:
            self._develop_timer.start()

    def _after_zoom(self) -> None:
        key = self.loupe.key
        if key is None:
            return
        if self.loupe.zoomed and key in self.full_cache:
            img, flag = self.full_cache[key]
            self.loupe.offer_image(key, img, QUALITY_FULL, flag)
        self._prefetch_viewer()

    # -- optional full RAW processing (FR-010d) --------------------------------------------

    @property
    def raw_developer(self) -> RawDeveloper:
        if self._raw_dev is None:
            self._raw_dev = RawDeveloper()
        return self._raw_dev

    def _maybe_develop(self, no_preview: bool = False) -> None:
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

    def _on_developed(self, res: DevelopResult) -> None:
        if res.key != self.loupe.key:
            return
        if res.image is None:
            self.loupe.set_develop_state(DevelopState.FAILED)
            return
        self.loupe.offer_image(res.key, pil_to_qimage(res.image), QUALITY_DEVELOPED, True)

    def _cancel_develop(self) -> None:
        if self._raw_dev is not None and self._raw_dev.busy:
            self._raw_dev.cancel()
        if self.loupe.state.develop_state is DevelopState.RUNNING:
            self.loupe.set_develop_state(DevelopState.IDLE)

    # -- sharpness mask (feature 006 US6, research R12) ---------------------------------------

    def toggle_sharpness_mask(self) -> None:
        """Shift+S in the large view / comparison: the sharp areas as a coloured overlay."""
        on = not self.loupe.show_mask
        self.store.set_setting("view.sharpness_mask", "true" if on else "false")
        self._set_mask_shown(on)
        self.notify("Sharpness mask on" if on else "Sharpness mask off", 1500)

    def _set_mask_shown(self, on: bool) -> None:
        self.loupe.show_mask = on
        self.compare.show_mask = on
        if on:
            if self.stack.currentIndex() == LOUPE_PAGE and self.loupe.key:
                self._prefetch_viewer()
            for k in self.compare.shown_keys():
                self._request_mask(k, Priority.VIEWER_CURRENT)
        self.loupe.update()
        self.compare.update()

    def _request_mask(self, key: str, prio: Priority) -> None:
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
                         tagged(gen, self.decode_pool.run, sharpness_mask_task, it, folder, QUALITY_EDGE))

    def _on_mask_result(self, key: Hashable, result: Any) -> None:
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

    def _mask_image(self, key: str) -> QImage | None:
        img = self._mask_cache.get(key)
        it = self.model.item(key)
        if img is not None and it is not None and img.text("signature") == it.signature:
            return img
        if self.loupe.show_mask or self.compare.show_mask:
            self._request_mask(key, Priority.VIEWER_CURRENT)
        return None

    def _mask_note(self, key: str) -> str | None:
        img = self._mask_image(key)
        if img is None:
            return "Sharpness mask …"
        return "No sharp areas found" if img.text("empty") == "1" else None

    def suggestion_settings_changed(self) -> None:
        """Level, reasons or near-duplicates changed in the settings: at once, no new analysis
        (FR-018); switching on from "off" measures the photos not measured yet."""
        self._mask_cache.clear()  # the colour may have changed
        self.rejects.reload_settings()
        self.rejects.recompute()
        self.rejects.start()
        self.exclusions_changed()  # feature 017: duplicates switched off → analyse them too
        self.loupe.update()
        self.compare.update()

    def toggle_suggested_filter(self) -> None:
        """Alt+B: only the "Suggested to remove" section."""
        on = not self.proxy.suggested_only
        self._apply_filter(lambda: self.proxy.set_suggested_only(on))

    def shutdown(self) -> None:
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
        self.model_download.cancel()
        self.subjects.stop()
        self.descriptions.stop()
        self.rejects._result_timer.stop()  # noqa: SLF001
        self._flush_descriptors()
        self.rejects.flush()
        self.subjects.flush()
        self.descriptions.flush()
        self.duplicates.flush()
        self._persist_queue.shutdown(wait=True)  # a suggestion still being saved finishes first
        self.gallery.flush_pending_save()
        self.flush_metadata(background=False)
        self._save_view_state()
        self.watcher.shutdown()
        self.jobs.shutdown()
        if self._raw_dev is not None:
            self._raw_dev.shutdown()
        self.people.store.close()
        if self.anonymous:  # feature 013: the dataset file is complete and alone on disk now
            self.store.close()

    # -- edits: rotate and crop (feature 017) ---------------------------------------------------

    def edit_targets(self) -> list[str]:
        """The photos an edit acts on: the shown one in the large view or the comparison, else
        the selected tiles (a closed stack's tile: its shown frame only)."""
        page = self.stack.currentIndex()
        if page == LOUPE_PAGE:
            key = self.loupe.key
            return [key] if key else []
        if page == COMPARE_PAGE:
            cmp = self.compare.session
            key = cmp.focus_key if cmp is not None else None
            return [key] if key else []
        keys = self.gallery.list.selected_keys()
        if not keys:
            cur = self.gallery.list.current_key()
            keys = [cur] if cur else []
        return [k for k in keys if self.model.item(k) is not None]

    def apply_edit(self, edits: dict[str, PhotoEdit], label: str) -> None:
        """One undoable step that sets ``edits`` (key → new edit)."""
        if self.history is None:
            return
        change = {}
        for key, new in edits.items():
            it = self.model.item(key)
            if it is not None and it.edit != new:
                change[key] = (it.edit, new)
        if change:
            self.history.apply_edits(EditChange(change, label))

    def rotate_photos(self, quarter: int) -> None:
        """Mod+Alt+Right / Left: turn the photos 90° clockwise / counter-clockwise."""
        keys = self.edit_targets()
        items = [it for k in keys if (it := self.model.item(k)) is not None]
        if not items:
            return
        self.apply_edit({it.base_key: edits_mod.rotate(it.edit, quarter) for it in items},
                        "Rotate right" if quarter > 0 else "Rotate left")
        n = len(items)
        self.notify(("↻ Rotated" if quarter > 0 else "↺ Rotated") + (f" {n} photos" if n > 1 else ""), 1500)

    def _on_edit_change(self, change: EditChange, _undo: bool) -> None:
        """Show an applied / undone edit everywhere (tiles, their widths, large view, comparison)."""
        keys = list(change.item_keys)
        self.model.refresh(keys)
        self.gallery.list.doItemsLayout()
        self.gallery.list.viewport().update()
        if self.loupe.key in change.edits:
            it = self.model.item(self.loupe.key or "")
            if it is not None:
                self.loupe.item = it
                self.loupe.state = replace(self.loupe.state, scale=None)  # fit the new shape
            self.loupe.update()
        self.compare.update()

    # -- the crop tool (feature 017, US2) -------------------------------------------------------

    def start_crop(self) -> None:
        """R: open the crop tool on the shown photo (from the gallery: the large view first)."""
        if self.stack.currentIndex() != LOUPE_PAGE:
            self.open_loupe()
        it = self.model.item(self.loupe.key or "")
        if it is None or self.stack.currentIndex() != LOUPE_PAGE:
            return
        upright = ((it.full_width, it.full_height) if it.full_width and it.full_height else
                   (self.loupe.image.width(), self.loupe.image.height()) if self.loupe.image is not None else (1, 1))
        self.loupe.crop = CropSession.start(it.base_key, it.edit, upright)
        self.loupe.state = replace(self.loupe.state, scale=None)  # at fit
        self.loupe.update()
        self.update_key_hints()
        self.notify("Crop: drag the frame · A ratio · O portrait / landscape · Enter apply · Esc cancel", 4000)

    def _crop_done(self) -> None:
        self.loupe.crop = None
        self.loupe.update()
        self.update_key_hints()

    def crop_apply(self) -> None:
        crop = self.loupe.crop
        if crop is None:
            return
        self._crop_done()
        self.apply_edit({crop.key: crop.result()}, "Crop")
        self.notify("Cropped" if crop.result().crop is not None else "Crop removed", 1500)

    def crop_cancel(self) -> None:
        if self.loupe.crop is not None:
            self._crop_done()
            self.notify("Crop cancelled", 1500)

    def crop_reset(self) -> None:
        if self.loupe.crop is not None:
            self.loupe.crop.reset()
            self.loupe.update()

    def crop_aspect(self) -> None:
        if self.loupe.crop is not None:
            self.loupe.crop.next_aspect()
            self.loupe.update()

    def crop_orientation(self) -> None:
        if self.loupe.crop is not None:
            self.loupe.crop.flip_orientation()
            self.loupe.update()

    def _crop_step(self) -> tuple[float, float]:
        ch = self.registry.last_chord
        step = 0.1 if ch is not None and ch.shift else 0.01
        key = ch.key if ch is not None else ""
        return {"Left": (-step, 0.0), "Right": (step, 0.0), "Up": (0.0, -step), "Down": (0.0, step)}.get(key, (0.0, 0.0))

    def crop_move(self) -> None:
        if self.loupe.crop is not None:
            self.loupe.crop.move(*self._crop_step())
            self.loupe.update()

    def crop_resize(self) -> None:
        if self.loupe.crop is not None:
            self.loupe.crop.resize(*self._crop_step())
            self.loupe.update()

    def crop_rotate(self, quarter: int) -> None:
        """Turning while cropping: the photo turns (undoable) and the frame turns with it."""
        crop = self.loupe.crop
        it = self.model.item(crop.key) if crop is not None else None
        if crop is None or it is None:
            return
        self.apply_edit({it.base_key: edits_mod.rotate(it.edit, quarter)},
                        "Rotate right" if quarter > 0 else "Rotate left")
        crop.turn(quarter)
        self.loupe.update()
