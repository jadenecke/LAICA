"""Suggested rejects (006), subjects (007), descriptions and text search (010) and the background
work in the status bar — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

from collections.abc import Callable

from laica.core.grouping import Grouping
from laica.core.models import (
    Item,
    SuggestionChange,
    SuggestionStatus,
)
from laica.core.rejects import FACE_SEEN, Level, Reason
from laica.ui.gallery_model import (
    SuggestionInfo,
)
from laica.ui.window.base import WindowBase
from laica.ui.window.common import (
    ANALYSIS_JOBS,
    BACKGROUND_ACTIVE,
    LOUPE_PAGE,
    SUBJECT_KINDS,
)


class AnalysisMixin(WindowBase):
    # -- suggested rejects (feature 006) ---------------------------------------------------------

    def _suggestion_info(self, key: str) -> SuggestionInfo | None:
        e = self.rejects.entries.get(key)
        if e is not None:
            return SuggestionInfo(tuple(h.label for h in e.hits), e.confirmed)
        ref = self.rejects.dup_of.get(key)
        if ref is not None:
            it = self.model.item(ref)
            return SuggestionInfo((), False, it.display_name if it is not None else ref)
        return None

    def _refresh_rejects(self) -> None:
        """After the section or the tabs changed: counts, the large view, the key hints."""
        self.update_counts()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()
        self.update_key_hints()

    # -- background work in the status bar ------------------------------------------------------

    def note_input(self) -> None:
        """A key, click or scroll: background work goes back to its normal share at once."""
        self.descriptions.note_input()
        self.apply_idle_limits()

    def apply_idle_limits(self) -> None:
        """While the user is idle, background jobs (descriptors, panoramas, duplicates, off-screen
        thumbnails) may use all but one of the decode processes; one stays free for what the user
        asks for next."""
        idle = self.descriptions.user_idle()
        want = max(BACKGROUND_ACTIVE, self.decode_pool.processes - 1) if idle else BACKGROUND_ACTIVE
        if self.jobs.background_limit != want:
            self.jobs.set_background_limit(want)
        # Faces, subjects and sharpness checks: several analysis processes while idle, as far as
        # memory allows; back to one (and the extra processes let go) while the user works.
        lanes = self.analysis_slots() if idle else ANALYSIS_JOBS
        if self.jobs.limit("analysis") != lanes:
            self.jobs.set_limit("analysis", lanes)
        # The subject models on the GPU: one job at a time in a lane of their own (two processes on
        # one graphics chip were slower than one); on the CPU they share the parallel lane.
        alone = idle and lanes > 1 and self.subjects_on_gpu()
        for kind in SUBJECT_KINDS:
            self.jobs.set_group(kind, "gpu" if alone else "analysis", 1 if alone else lanes)
        if not idle and self.analysis_pool.started > ANALYSIS_JOBS:
            self.analysis_pool.shrink()

    def subjects_on_gpu(self) -> bool:
        from laica.imaging import accelerator

        return accelerator.wants_gpu(self.store.get_setting("ai.accelerator")) and accelerator.gpu_provider() is not None

    def analysis_slots(self) -> int:
        """Analysis jobs at once while idle: up to ``analysis_processes()``, and no more than half
        of the memory the system can give out holds (its figure includes caches it would free)."""
        from laica.imaging.decode_pool import ANALYSIS_PROCESS_BYTES, analysis_processes
        from laica.platform import memory

        n = analysis_processes()
        free = memory.available_bytes()
        if free is not None:
            n = min(n, int(free * 0.5) // ANALYSIS_PROCESS_BYTES)
        return max(1, n)

    def _update_tasks(self) -> None:
        if self._shut_down:
            return
        self.apply_idle_limits()
        running = self.tasks.update()
        self.status.set_tasks(running, self.tasks.stages())

    def _analysis_open(self) -> bool:
        return self.session is not None and not self._shut_down

    def _unanalysed(self, done: Callable[[Item], bool]) -> bool:
        skip = self.analysis_excluded()  # feature 017: duplicates do not wait for an analysis
        return any(not it.missing and it.base_key not in skip and not done(it) for it in self.model.items)

    def _descriptions_waiting(self) -> bool:
        dc = self.descriptions
        if not self._analysis_open() or not dc.enabled or dc.models_ok is False:
            return False
        return self._unanalysed(lambda it: self.model.is_hidden_frame(it.base_key) or dc.described(it.base_key)
                                or it.base_key in dc._pending)  # noqa: SLF001

    # -- descriptions and text search (feature 010) ----------------------------------------------

    def offer_model_download(self, startup: bool = False) -> None:
        """Ask to download missing description models (at start-up: only when describing is on
        and the user did not choose "Don't ask again")."""
        self.model_download.offer(startup)

    def models_installed(self) -> None:
        """The description models arrived: describe the open folder."""
        dc = self.descriptions
        dc.models_ok = None
        dc.missing_noted = False
        if dc.ready():
            self.notify("Description models installed — describing the photos", 4000)
            dc.start()
        else:
            self.notify("Description models installed; describing photos is off in the Settings", 5000)
        self.update_sidebar_description()

    def on_descriptions_changed(self) -> None:
        """New descriptions (DescriptionsController, debounced): the sidebar line and the content
        names of groups."""
        self.update_sidebar_description()
        self.refresh_content_names()

    def update_sidebar_description(self) -> None:
        it = self.shown_item()
        dc = self.descriptions
        if it is None or not dc.enabled or dc.models_ok is False and it.base_key not in dc.index:
            self.sidebar.set_description(None)
            return
        caption = dc.caption(it.base_key)
        if caption is None and not it.missing:
            dc.prioritise(it.base_key)
        shown = (dc.detail(it.base_key) or caption) if caption is not None else None  # the longer one
        self.sidebar.set_description(shown, pending=caption is None and not it.missing
                                     and it.base_key not in dc.unreadable)

    def refresh_content_names(self) -> None:
        """Feature 010 (US3): group names follow the descriptions (no user name, preference on)."""
        if self.grouping is None:
            return
        if self.content_names(self.grouping) != self.grouping.content_names:
            self.show_grouping(self.grouping)  # sets the names
            self.gallery.list.viewport().update()

    def content_names(self, grouping: Grouping) -> dict[str, str]:
        from laica.core.descriptions import GroupRef, content_names

        if not self.descriptions.enabled or not self.store.get_bool("descriptions.group_names"):
            return {}
        refs = []
        for g in grouping.groups:
            if g.name:  # the user's name wins
                continue
            first = self.model.item(g.members[0])  # members are in capture order
            t = first.capture_time if first is not None else None
            members = tuple(k for k in g.members if not self.model.is_hidden_frame(k))
            refs.append(GroupRef(g.id, members, t.strftime("%Y-%m-%d") if t else "",
                                 t.strftime("%H-%M") if t else ""))
        return {gid: name for gid, (name, _src)
                in content_names(refs, self.descriptions.index, per_folder=grouping.by_folder).items()}

    def text_search(self, query: str) -> None:
        self.descriptions.search_text(query)

    def similar_photos(self) -> None:
        """Alt+S: the photos most like the selected one (US4)."""
        self.descriptions.search_similar(self._current_key())

    def search_caption(self) -> None:
        """Alt+D: a search for the selected photo's whole description (US2)."""
        key = self._current_key()
        caption = self.descriptions.caption(key) if key else None
        if not caption:
            self.notify("This photo is not described yet", 2000)
            return
        self.text_search(caption.rstrip("."))

    def show_search(self, search: object, message: str) -> None:
        """A search's result (DescriptionsController.on_search): the matches as a gallery filter,
        best first; or a note when nothing matches."""
        from laica.core.text_search import Search, SearchKind

        if not isinstance(search, Search):
            if message:
                self.notify(message, 3000)
            return
        if self.stack.currentIndex() != LOUPE_PAGE and self.gallery.list.group_rows:
            self.set_group_gallery(False)  # a search is one list in match order
        if search.kind is SearchKind.TEXT:
            label = f"“{search.query}”"
        else:
            it = self.model.item(search.query)
            label = f"Similar to {it.display_name if it is not None else search.query}"
        self._search_label = label
        self._search_pending = search.pending
        self._apply_filter(lambda: self.proxy.set_text_matches(search.keys))
        if self.stack.currentIndex() != LOUPE_PAGE and self.proxy.rowCount():
            self.gallery.list.select_row(0)
            self.gallery.list.scrollToTop()

    def _faces_waiting(self) -> bool:
        pc = self.people
        if not self._analysis_open() or not pc.active or pc.folder in pc._cleared:  # noqa: SLF001
            return False
        return self._unanalysed(lambda it: pc.analysed.get(it.base_key) == it.signature
                                or it.base_key in pc._pending)  # noqa: SLF001

    def _quality_waiting(self) -> bool:
        rc = self.rejects
        if not self._analysis_open() or rc.level is Level.OFF:
            return False
        return self._unanalysed(lambda it: it.base_key in rc.measures or it.base_key in rc.unreadable
                                or it.base_key in rc._pending)  # noqa: SLF001

    def _subjects_waiting(self) -> bool:
        sc = self.subjects
        if not self._analysis_open() or not sc.enabled:
            return False
        return self._unanalysed(lambda it: sc.analysed(it.base_key) or it.base_key in sc._pending)  # noqa: SLF001

    def on_subjects_changed(self) -> None:
        """New subjects / objects or subject focus (SubjectsController, debounced): re-derive the
        suggestions, the groups (rule 4b), the sidebar and the frames."""
        if self._shut_down:
            return
        timer = self.rejects._result_timer  # noqa: SLF001 - share the suggestions' debounce
        if not timer.isActive():
            timer.start()
        if not self.subjects.busy:
            self.request_regroup()  # rule 4b: once a day's subjects are complete
        if self.proxy.person_filter is not None:
            self._apply_filter(self.proxy.refilter)  # filters by object follow new results
        self.update_sidebar_subjects()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()

    def update_sidebar_subjects(self) -> None:
        """The sidebar's subjects line (Type section) for the shown photo (FR-011)."""
        it = self.shown_item()
        self.sidebar.set_subjects(self.subjects.describe(it.base_key) if it is not None else None)

    def on_section_changed(self) -> None:
        """The section's members changed (RejectsController.recompute)."""
        if self.proxy.suggested_only:
            self.proxy.refilter()
        lst = self.gallery.list
        if lst.group_flow or lst.group_rows:
            lst.doItemsLayout()
        lst.viewport().update()

    def _on_suggestion_change(self, change: SuggestionChange, undo: bool) -> None:
        """History callback for answers to suggestions (marks and states together)."""
        self.rejects.applied(change, undo)
        self.model.refresh(change.item_keys)
        self.update_counts()
        if self.proxy.active:
            self.update_filter_label()
        if self.gallery.list.group_rows:
            self.gallery.list.viewport().update()
        self.update_photo_info()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()
        self.exclusions_changed()  # feature 017: a duplicate taken back is analysed now

    def _section_rows(self) -> list[int]:
        return [r for r in range(self.proxy.rowCount())
                if (k := self.proxy.key_at(r)) is not None and k in self.rejects.entries]

    def _go_to_row(self, row: int) -> None:
        if self.stack.currentIndex() == LOUPE_PAGE:
            key = self.proxy.key_at(row)
            if key:
                self._loupe_row = row
                self.show_in_loupe(key)
        else:
            self.gallery.list.select_row(row)

    def _next_in_section(self, base_row: int | None) -> None:
        """After a photo left the section: the photo now in its place, if it is in the section."""
        rows = self._section_rows()
        if not rows:
            if self.stack.currentIndex() == LOUPE_PAGE and base_row is not None:
                self._go_to_row(min(base_row, max(0, self.proxy.rowCount() - 1)))
            return
        target = next((r for r in rows if base_row is not None and r >= base_row), rows[-1])
        self._go_to_row(target)

    def jump_to_suggestions(self) -> None:
        """Shift+R: the first photo of "Suggested to remove"."""
        rows = self._section_rows()
        if not rows:
            self.notify("No suggestions to remove" + (" yet — still analysing" if self.rejects.busy else ""), 2500)
            return
        self._go_to_row(rows[0])
        if self.stack.currentIndex() != LOUPE_PAGE:
            self.gallery.list.scrollTo(self.proxy.index(rows[0], 0),
                                       self.gallery.list.ScrollHint.PositionAtTop)

    def step_suggestion(self, step: int) -> None:
        """B / Shift+B: next / previous open suggestion (wraps)."""
        open_rows = [r for r in self._section_rows()
                     if not self.rejects.entries[self.proxy.key_at(r) or ""].confirmed]
        if not open_rows:
            self.notify("No open suggestions", 2000)
            return
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        row = self.proxy.row_of(current) if current else None
        if row is None:
            target = open_rows[0] if step > 0 else open_rows[-1]
        elif step > 0:
            target = next((r for r in open_rows if r > row), open_rows[0])
        else:
            target = next((r for r in reversed(open_rows) if r < row), open_rows[-1])
        self._go_to_row(target)

    def _apply_suggestion_change(self, change: SuggestionChange | None, message: str) -> bool:
        if change is None or self.history is None:
            return False
        self.history.apply_suggestions(change)
        undo = self.registry.action("edit.undo").shortcut_label()
        self.notify(f"{message} ({undo} undoes)", 3000)
        return True

    def reject_all_suggested(self) -> None:
        """Mod+Shift+B: every open suggestion that is shown (filters respected) → rejected."""
        keys = [k for k in self.proxy.visible_keys() if k in self.rejects.entries]
        change = self.rejects.reject_all_change(keys)
        n = sum(1 for k in keys if not self.rejects.entries[k].confirmed)
        if not self._apply_suggestion_change(change, f"{n} suggested photo{'s' if n != 1 else ''} rejected"):
            self.notify("No open suggestions", 2000)

    def dismiss_suggestions(self) -> None:
        """D: "Not a reject" — the selected suggestions go back where they belong."""
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        if in_loupe:
            tiles = [self.loupe.key] if self.loupe.key else []
        else:
            tiles = self.gallery.list.selected_keys() or (
                [k] if (k := self.gallery.list.current_key()) else [])
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        base_row = self.proxy.row_of(current) if current else None
        was_section = current is not None and self.model.in_section(current)
        change = self.rejects.dismiss_change(tiles)
        n = len([k for k in tiles if k in self.rejects.entries or k in self.rejects.dup_of])
        if not self._apply_suggestion_change(change, f"Not a reject: {n} photo{'s' if n != 1 else ''} back"):
            self.notify("This photo is not suggested", 2000)
            return
        if was_section and current is not None and not self.model.in_section(current):
            self._next_in_section(base_row)

    def toggle_suggestion_details(self) -> None:
        """Shift+D in the large view: where LAICA looked and why."""
        key = self.loupe.key
        if key is None or (key not in self.rejects.entries and key not in self.rejects.dup_of):
            self.notify("This photo is not suggested", 2000)
            return
        self.loupe.show_details = not self.loupe.show_details
        self.loupe.update()

    def _suggestion_details(self, key: str) -> tuple[list[str], list[tuple[tuple[float, float, float, float], str]],
                                                       tuple[float, float, float, float] | None]:
        """(detail texts, checked face boxes, sharpest area) for the large view."""
        e = self.rejects.entries.get(key)
        texts = [f"{h.label}: {h.detail}" for h in e.hits] if e is not None else []
        ref = self.rejects.dup_of.get(key)
        if ref is not None:
            it = self.model.item(ref)
            texts.append(f"Weaker near-duplicate: {it.display_name if it else ref} of the same moment is sharper")
        m = self.rejects.measures.get(key)
        faces = []
        for f in self.rejects.faces_of(key):
            if f.focus is None:
                label = "face"
            elif f.focus != f.focus:  # NaN
                label = "face: cannot judge"
            else:
                label = f"face focus {f.focus:.2f} ({'soft' if f.focus <= 0.3 else 'sharp'})"
            faces.append((f.box, label))
        return texts, faces, (m.sharpest_box() if m is not None else None)

    def _subject_detail(self, key: str) -> str | None:
        """"Show why" outlines the main subject when rule 6b judged it (feature 007, FR-006)."""
        e = self.rejects.entries.get(key)
        if e is None or self.rejects.subject_of(key) is None or any(f.box[2] >= FACE_SEEN for f in self.rejects.faces_of(key)):
            return None
        if not any(h.reason.value in ("SUBJECT_SOFT", "BLURRED") for h in e.hits):
            return None
        info = self.subjects.info(key)
        name = info.subject_name if info is not None else None
        focus = self.subjects.focus_text(key)
        return f"subject{': ' + name if name else ''}" + (f" — focus {focus}" if focus else "")

    def toggle_group_duplicates(self, group_id: str | None = None) -> None:
        """Mod+Shift+D / group right-click: weaker near-duplicates in this group on / off."""
        if group_id is None:
            g = self.current_group()
            group_id = g.id if g is not None else None
        if group_id is None or self.grouping is None or self.grouping.by_id(group_id) is None:
            self.notify("This photo is not in a group", 2000)
            return
        g = self.grouping.by_id(group_id)
        assert g is not None
        on = group_id not in self.rejects.dup_groups
        self.rejects.set_dup_group(group_id, on)
        n = sum(1 for k in g.members if k in self.rejects.dup_of)
        name = self.grouping.display_name(g)
        self.notify(f"Weaker duplicates in “{name}”: {n} marked" if on else
                    f"Weaker duplicates in “{name}” off", 3000)

    def reject_group_duplicates(self, group_id: str | None = None) -> None:
        """Alt+Shift+X: the marked duplicates of this group → rejected (they stay in the group)."""
        if group_id is None:
            g = self.current_group()
            group_id = g.id if g is not None else None
        change = self.rejects.group_reject_change(group_id) if group_id else None
        n = len(change.item_keys) if change is not None else 0
        if not self._apply_suggestion_change(change, f"{n} weaker duplicate{'s' if n != 1 else ''} rejected"):
            self.notify("No marked duplicates in this group", 2000)

    def _loupe_suggestion(self, key: str) -> tuple[tuple[str, ...], bool] | None:
        e = self.rejects.entries.get(key)
        if e is not None:
            return tuple(h.label for h in e.hits), e.confirmed
        if key in self.rejects.dup_of:
            return ("Weaker near-duplicate",), False
        return None

    # -- duplicates first (feature 017, contracts/analysis-order.md) -------------------------------

    def duplicate_detection_on(self) -> bool:
        return self.rejects.level is not Level.OFF and Reason.COPY not in self.rejects.off

    def analysis_excluded(self) -> set[str]:
        """Photos that are not analysed: exact duplicates whose suggestion is not taken back."""
        if not self.duplicate_detection_on():
            return set()
        out = set()
        for key in self.duplicates.copy_of:
            st = self.rejects.states.get(key)
            if st is not None and st.state is SuggestionStatus.DISMISSED and Reason.COPY.value in st.reasons:
                continue
            out.add(key)
        return out

    def start_analyses(self, *, force: bool = False) -> None:
        """Panorama shifts, faces, subjects, quality and descriptions — once the duplicate check is
        done (or switched off). Runs again when fewer photos are excluded than at the last start."""
        if self.session is None or self._shut_down:
            return
        if self.duplicate_detection_on() and not self.duplicates.done:
            return
        excluded = frozenset(self.analysis_excluded())
        last = getattr(self, "_analyses_excluded", None)
        if not force and last is not None and not (last - excluded):
            return  # started already, and nobody new may be analysed
        self._analyses_excluded = excluded
        self.queue_pano_pairs()  # feature 004: patterns need the analysis first
        self.people.start()  # feature 005: faces after the descriptors
        self.subjects.start()  # feature 007: subjects first — the suggestions judge them
        self.rejects.start()  # feature 006: quality measurements after the subjects
        self.descriptions.start()  # feature 010: descriptions last in the analysis lane

    def duplicates_settled(self) -> None:
        """The duplicate check has nothing left to do."""
        self.start_analyses()

    def exclusions_changed(self) -> None:
        """A duplicate suggestion was answered, a copy found or detection switched: photos that are
        no longer excluded are analysed now."""
        last = getattr(self, "_analyses_excluded", None)
        if last is not None and last - frozenset(self.analysis_excluded()):
            self.start_analyses()
