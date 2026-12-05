"""The information sidebar — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

import json
from collections.abc import Hashable
from typing import TYPE_CHECKING, Any

from laica.core.metadata import format_exposure
from laica.core.models import (
    ExposureInfo,
    Item,
    Mark,
    SortOrder,
    StackOrigin,
)
from laica.imaging.decode_pool import (
    exposure_task,
)
from laica.imaging.prefetch import Priority
from laica.ui.loupe_view import (
    zoom_percent,
)
from laica.ui.sidebar import InfoPanelContent
from laica.ui.window.common import (
    COMPARE_PAGE,
    EXPOSURE_CACHE_SIZE,
    GALLERY_PAGE,
    LOUPE_PAGE,
)

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow


class SidebarMixin:
    # -- information sidebar --------------------------------------------------------------

    @property
    def sidebar_on(self: MainWindow) -> bool:
        return self.store.get_bool("view.sidebar")

    def _save_sidebar_layout(self: MainWindow, sizes: dict[str, int]) -> None:
        if not self.store.read_only:
            self.store.set_setting("view.sidebar_layout", json.dumps(sizes) if sizes else "")

    def toggle_sidebar(self: MainWindow) -> None:
        self.set_sidebar_visible(self.sidebar.isHidden())

    def set_sidebar_visible(self: MainWindow, visible: bool) -> None:
        self.sidebar.setVisible(visible)
        if visible != self.sidebar_on and not self.store.read_only:
            self.store.set_setting("view.sidebar", "true" if visible else "false")
        if visible:
            self.update_sidebar()

    def update_sidebar(self: MainWindow) -> None:
        self.update_counts()
        self.update_filter_label()
        self.update_sidebar_view()
        self.update_photo_info()

    def shown_item(self: MainWindow) -> Item | None:
        """The photo the sidebar describes: the large view's photo, or the gallery's current one."""
        page = self.stack.currentIndex()
        if page == COMPARE_PAGE:
            key = self.compare.session.focus_key if self.compare.session is not None else None
        else:
            key = self.loupe.key if page == LOUPE_PAGE else self.gallery.list.current_key() if page == GALLERY_PAGE else None
        return self.model.item(key) if key else None

    def update_sidebar_view(self: MainWindow) -> None:
        """The view item in the status bar (feature 008; formerly the sidebar's View section)."""
        page = self.stack.currentIndex()
        size = f"{self.gallery.delegate.thumb_size} px"
        if page == LOUPE_PAGE:
            level = "Fit" if self.loupe.state.scale is None else zoom_percent(self.loupe.state.scale)
            self.status.set_view(f"Large view · {level}", gallery=False, short=f"◻  Large view · {level}")
        elif page == GALLERY_PAGE:
            if self.gallery.list.group_rows:
                n = len(self.gallery.list.header_rects())
                self.status.set_view(f"Group gallery · {n} group{'s' if n != 1 else ''} · "
                                     f"{self.proxy.rowCount()} photos", gallery=True, short=f"▤  Groups · {size}")
            else:
                self.status.set_view(f"Gallery · {self.proxy.rowCount()} shown", gallery=True,
                                     short=f"▦  Gallery · {size}")
        elif page == COMPARE_PAGE:
            self.status.set_view(f"Comparison · {self.compare.counter_text()}", gallery=False,
                                 short=f"⊞  Comparison · {self.compare.counter_text()}")
        else:
            self.status.set_view("", gallery=True)

    def update_photo_info(self: MainWindow) -> None:
        """Rebuild the photo section; ask for exposure data it does not have yet.

        Exposure data is never read during a folder load (perf P4): in the gallery it is requested
        once the metadata pass has settled and navigation has paused.
        """
        it = self.shown_item()
        if it is None:
            self.sidebar.set_photo(None)
            self.sidebar.set_histogram(None)
            return
        if self.sidebar.isHidden():
            return
        self._update_histogram(it.base_key)
        self._update_group_section(it)
        self._update_type_section(it)
        self.sidebar.set_subjects(self.subjects.describe(it.base_key))
        self._highlight_people()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self._request_exposure([it.base_key, *self._neighbour_keys(1)])
        elif self.stack.currentIndex() == COMPARE_PAGE:
            self._request_exposure([it.base_key])
        elif self.metadata_settled and it.base_key not in self.exposure_cache:
            self._exposure_timer.start()
        exposure = self.exposure_cache.get(it.base_key)
        loading = "…"
        f = format_exposure(exposure) if exposure is not None else dict.fromkeys(
            ("camera", "lens", "focal_length", "aperture", "shutter", "iso", "bias"), loading)
        when = it.capture_time.strftime("%Y-%m-%d %H:%M:%S") if it.capture_time else "—"
        if it.capture_time_is_fallback and it.capture_time:
            when += " (file time)"
        row = self.proxy.row_of(it.base_key)
        position = f"{row + 1} of {self.proxy.rowCount()}" if row is not None else "—"
        mark = {Mark.KEEP: "Keep", Mark.REJECT: "Reject"}.get(it.mark, "—")
        rating = "★" * it.rating + "☆" * (5 - it.rating) if it.rating else "—"
        self.sidebar.set_photo(InfoPanelContent((
            ("File", " + ".join(fl.name for fl in it.image_files)),
            ("Captured", when),
            ("Camera", f["camera"]),
            ("Lens", f["lens"]),
            ("Focal length", f["focal_length"]),
            ("Aperture", f["aperture"]),
            ("Shutter", f["shutter"]),
            ("ISO", f["iso"]),
            ("Exposure", f["bias"]),
            ("Position", position),
            ("Mark", mark),
            ("Rating", rating),
        )))

    def _update_histogram(self: MainWindow, key: str) -> None:
        """The sidebar histogram from the image already in memory: the large view's preview when
        it shows this photo, else the gallery thumbnail (feature 006 change request)."""
        from laica.ui.histogram import compute

        img = self.loupe.image if (self.stack.currentIndex() == LOUPE_PAGE and self.loupe.key == key) else None
        if img is None or img.isNull():
            img = self.model.thumbs.get(key)
        if img is None or img.isNull():
            self.sidebar.set_histogram(None)
            return
        cache_key = (key, img.cacheKey())
        if self._histogram_key != cache_key:
            self._histogram_key = cache_key
            self._histogram = compute(img)
        self.sidebar.set_histogram(self._histogram)

    def _update_type_section(self: MainWindow, it: Item) -> None:
        """The sidebar's Type section (feature 004, FR-005): description, origin, evidence."""
        if it.shot is None:
            self.sidebar.set_type("Reading …" if not self.metadata_settled else None)
            return
        t = self.model.type_of(it.base_key)
        st = self.model.stack_of(it.base_key)
        origin = ""
        if st is not None:
            origin = {StackOrigin.CAMERA: "Stack from the camera's markings",
                      StackOrigin.SUGGESTED: "Stack suggested by LAICA",
                      StackOrigin.CONFIRMED: "Stack confirmed by you",
                      StackOrigin.USER: "Stack made by you"}[st.origin]
        elif t.label:
            origin = "From the camera's markings"
        self.sidebar.set_type(t.description, origin, it.shot.evidence)

    def _update_group_section(self: MainWindow, it: Item) -> None:
        """The sidebar's Group section (FR-038)."""
        if not self.model.groups_enabled:
            label = self.registry.action("view.groups").shortcut_label()
            self.sidebar.set_group(None, note=f"Groups are off ({label} shows them)")
            return
        if self.model.sort_order is not SortOrder.CAPTURE_TIME:
            self.sidebar.set_group(None, note="Groups are shown when sorted by capture time")
            return
        g = self.grouping.find(it.base_key) if self.grouping is not None else None
        if g is None:
            self.sidebar.set_group(None, note="" if self.grouping_settled else "Finding groups …")
            return
        assert self.grouping is not None
        items = [self.model.item(k) for k in g.members]
        kept = sum(1 for m in items if m is not None and m.mark is Mark.KEEP)
        rejected = sum(1 for m in items if m is not None and m.mark is Mark.REJECT)
        position = f"Photo {g.members.index(it.base_key) + 1} of {len(g.members)}"
        self.sidebar.set_group(self.grouping.display_name(g), position, f"✓ {kept} kept  ·  ✕ {rejected} rejected")

    def _request_selected_exposure(self: MainWindow) -> None:
        if self._shut_down or not self.metadata_settled or self.stack.currentIndex() != GALLERY_PAGE:
            return
        key = self.gallery.list.current_key()
        if key is not None:
            self._request_exposure([key])

    def _request_exposure(self: MainWindow, keys: list[str]) -> None:
        if self.session is None:
            return
        folder, gen = self.session.folder_path, self._generation
        for i, key in enumerate(keys):
            it = self.model.item(key)
            if it is None or it.missing or key in self.exposure_cache:
                continue
            self.exposure_requests += 1
            prio = Priority.VIEWER_CURRENT if i == 0 else Priority.VIEWER_NEIGHBOUR
            self.jobs.submit(("info", key), prio,
                             lambda it=it: (gen, self.decode_pool.run(exposure_task, it, folder)))

    def _on_exposure_result(self: MainWindow, key: Hashable, result: Any) -> None:
        assert isinstance(key, tuple)
        item_key = str(key[1])
        if isinstance(result, Exception):
            info = ExposureInfo()
        else:
            gen, info = result
            if gen != self._generation:
                return
        self.exposure_cache[item_key] = info
        self.exposure_cache.move_to_end(item_key)
        while len(self.exposure_cache) > EXPOSURE_CACHE_SIZE:
            self.exposure_cache.popitem(last=False)
        it = self.shown_item()
        if it is not None and it.base_key == item_key:
            self.update_photo_info()
