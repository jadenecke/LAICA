"""Decisions, filters and finish — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from laica.core.export import ExportEntry
from laica.core.faces import FilterMode
from laica.core.history import Change, mark_change
from laica.core.models import (
    DecisionChange,
    EditChange,
    GroupingChange,
    Mark,
    PeopleChange,
    StackChange,
    SuggestionChange,
)
from laica.imaging.crop_render import crop_jpeg_task
from laica.ui.gallery_model import (
    TYPE_FILTERS,
)
from laica.ui.window.base import WindowBase
from laica.ui.window.common import (
    COMPARE_PAGE,
    LOUPE_PAGE,
    TYPE_CHIPS_BY_FILTER,
    TYPE_FILTER_BY_CHIP,
)


class DecisionsMixin(WindowBase):
    # -- decisions (US2) -----------------------------------------------------------------

    def decision_targets(self) -> list[str]:
        if self.stack.currentIndex() == LOUPE_PAGE:
            key = self.loupe_key()
            return self.expand_closed_stacks([key]) if key else []
        keys = self.gallery.list.selected_keys()
        if not keys:
            cur = self.gallery.list.current_key()
            keys = [cur] if cur else []
        return self.expand_closed_stacks(keys)

    def expand_closed_stacks(self, keys: list[str]) -> list[str]:
        """A closed stack's tile stands for all its frames (feature 004, FR-010)."""
        out: dict[str, None] = {}
        for k in keys:
            st = self.model.stack_of(k)
            if st is not None and st.id not in self.model.open_stacks:
                out.update(dict.fromkeys(st.members))
            else:
                out[k] = None
        return list(out)

    def loupe_key(self) -> str | None:
        return self.loupe.key

    def set_mark(self, mark: Mark) -> None:
        if self.session is None or self.history is None:
            return
        keys = [k for k in self.decision_targets() if self.model.item(k) is not None]
        if not keys:
            return
        lst = self.gallery.list
        current = lst.current_key()
        base_row = self.proxy.row_of(current) if current else None
        was_section = current is not None and self.model.in_section(current)
        suggestion = self.rejects.mark_change(keys, mark)  # feature 006: answers a suggestion too
        if suggestion is not None:
            self.history.apply_suggestions(suggestion)
        else:
            self.history.apply(mark_change(self.session, keys, mark))
        self._decision_feedback({Mark.KEEP: "✓ Kept", Mark.REJECT: "✕ Rejected"}.get(mark, "Mark cleared"))
        advance = mark is not Mark.NONE and self.store.get_bool("auto_advance")
        if was_section and current is not None and not self.model.in_section(current):
            self._next_in_section(base_row)  # taken back: carry on with the section (T026)
            return
        self.after_decision(keys, base_row, advance)

    def after_decision(self, keys: list[str], base_row: int | None, advance: bool) -> None:
        """Keep the selection sensible after a decision (filters, auto-advance)."""
        if self.stack.currentIndex() == LOUPE_PAGE:
            if advance:
                cur = self.loupe.key
                row = self.proxy.row_of(cur) if cur else None
                self.advance_to_undecided(self._loupe_row - 1 if row is None else row)
            return
        lst = self.gallery.list
        current = lst.current_key()
        if self.proxy.active:
            self.proxy.refilter()
        if base_row is None:
            return
        still_visible = current is not None and self.proxy.row_of(current) is not None
        if advance:
            now = self.proxy.row_of(current) if current and still_visible else None
            self.advance_to_undecided(base_row - 1 if now is None else now)
            return
        if still_visible:
            return
        row = min(base_row, self.proxy.rowCount() - 1)
        if row >= 0:
            lst.select_row(row)

    def advance_to_undecided(self, start: int) -> None:
        """Auto-advance (feature 009, research R6): the next shown photo that is neither kept nor
        rejected, wrapping; a closed stack's tile is decided only when all its frames are."""
        from laica.core.navigation import next_undecided

        marks = []
        for row in range(self.proxy.rowCount()):
            key = self.proxy.key_at(row) or ""
            frames = [it for k in self.expand_closed_stacks([key]) if (it := self.model.item(k)) is not None]
            marks.append(Mark.NONE if any(it.mark is Mark.NONE for it in frames) else Mark.KEEP)
        found = next_undecided(marks, start)
        if found is None:
            self.notify("All photos are decided" + (" in this filter" if self.proxy.active else ""), 3000)
            return
        if self.stack.currentIndex() == LOUPE_PAGE:
            target = self.proxy.key_at(found)
            if target is not None:
                self._loupe_row = found
                self.show_in_loupe(target)
        else:
            self.gallery.list.select_row(found)

    # -- filters (FR-019) ------------------------------------------------------------------

    def set_mark_filter(self, mark: Mark | None) -> None:
        self._apply_filter(lambda: self.proxy.set_mark_filter(mark))

    def set_min_rating(self, rating: int) -> None:
        self._apply_filter(lambda: self.proxy.set_min_rating(rating))

    def set_unrated_only(self, on: bool) -> None:
        self._apply_filter(lambda: self.proxy.set_unrated_only(on))

    def set_type_filter(self, name: str | None) -> None:
        """Mod+5…Mod+8 (feature 004, FR-019): composites / brackets / panoramas / plain photos;
        the same key (or chip) again switches the type filter off."""
        if name == self.proxy.type_filter:
            name = None
        self._apply_filter(lambda: self.proxy.set_type_filter(name))

    def jump_stack(self, step: int) -> None:
        """Alt+Shift+Down / Up (FR-020): the next / previous stack in gallery order."""
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        row = self.proxy.row_of(current) if current else None
        here = self.model.stack_of(current) if current else None
        rows = range((row if row is not None else -1) + step, self.proxy.rowCount() if step > 0 else -1, step)
        for r in rows:
            key = self.proxy.key_at(r)
            st = self.model.stack_of(key) if key else None
            if st is not None and (here is None or st.id != here.id):
                if step < 0:  # land on the stack's first shown frame
                    while r > 0 and (k := self.proxy.key_at(r - 1)) and self.model.stack_of(k) is st:
                        r -= 1
                if in_loupe:
                    self._loupe_row = r
                    key = self.proxy.key_at(r)
                    if key:
                        self.show_in_loupe(key)
                else:
                    self.gallery.list.select_row(r)
                return
        self.notify("No next stack" if step > 0 else "No previous stack", 2000)

    def folder_step(self, step: int) -> None:
        """Mod+Alt+Down / Up (feature 012): the first photo of the next folder, or of the current
        folder (if not already there) and then the previous one, in gallery order."""
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        n = self.proxy.rowCount()
        folders = [it.subfolder if (k := self.proxy.key_at(r)) and (it := self.model.item(k)) else ""
                   for r in range(n)]
        if not any(folders):
            self.notify("No subfolders", 2000)
            return
        if not self.folders_separated:
            self.notify("Folders are not separated (View ▸ Separate folders)", 3000)
            return
        row = self.proxy.row_of(current) if current else None
        r = row if row is not None else 0
        if step > 0:
            target = next((i for i in range(r + 1, n) if folders[i] != folders[r]), None)
            if target is None:
                self.notify("Last folder", 2000)
                return
        else:
            start = r
            while start > 0 and folders[start - 1] == folders[r]:
                start -= 1
            if start < r:
                target = start
            elif start == 0:
                self.notify("First folder", 2000)
                return
            else:
                target = start - 1
                while target > 0 and folders[target - 1] == folders[start - 1]:
                    target -= 1
        if in_loupe:
            self._loupe_row = target
            key = self.proxy.key_at(target)
            if key:
                self.show_in_loupe(key)
        else:
            self.gallery.list.select_row(target)

    def clear_filters(self) -> None:
        if not self.proxy.active:
            st = self._open_stack_here()
            if st is not None:  # Escape without a filter closes the open stack
                self.close_stack(st)
            return
        self.descriptions.clear_search()  # feature 010
        self._apply_filter(self.proxy.clear_filters)

    def on_filter_chip(self, name: str) -> None:
        """A sidebar filter chip (FR-040): the same as its key; an active chip switches off."""
        marks = {"Kept": ("filter.mark_kept", Mark.KEEP), "Rejected": ("filter.mark_rejected", Mark.REJECT),
                 "Unmarked": ("filter.mark_unmarked", Mark.NONE)}
        if name == "Clear":
            self.registry.trigger("filter.clear")
        elif name in marks:
            action, mark = marks[name]
            self.registry.trigger("filter.mark_all" if self.proxy.mark_filter is mark else action)
        elif name == "Unrated":
            if self.proxy.unrated_only:
                self.set_unrated_only(False)
            else:
                self.registry.trigger("filter.unrated")
        elif name.startswith("★"):
            n = int(name[1:])
            self.registry.trigger("filter.min_0" if self.proxy.min_rating == n else f"filter.min_{n}")
        elif name in TYPE_FILTER_BY_CHIP:
            self.set_type_filter(TYPE_FILTER_BY_CHIP[name])
        elif name == "Suggested":
            self.toggle_suggested_filter()
        self.focus_main_view()

    def _apply_filter(self, change: Callable[[], None]) -> None:
        in_loupe = self.stack.currentIndex() == LOUPE_PAGE
        current = self.loupe.key if in_loupe else self.gallery.list.current_key()
        change()
        self.update_filter_label()
        if in_loupe:
            row = self.proxy.row_of(current) if current else None
            if row is not None:
                self._loupe_row = row
            self._prefetch_viewer()
            self.update_sidebar_view()
            self.update_photo_info()
            return
        row = self.proxy.row_of(current) if current else None
        if row is None and self.proxy.rowCount():
            row = 0
        if row is not None:
            self.gallery.list.select_row(row)
        self._on_visible_changed()

    def update_filter_label(self) -> None:
        """The active filter, in the status bar's filter item (FR-019; feature 008)."""
        parts = []
        names = {Mark.KEEP: "Kept", Mark.REJECT: "Rejected", Mark.NONE: "Unmarked"}
        if self.proxy.mark_filter is not None:
            parts.append(names[self.proxy.mark_filter])
        if self.proxy.min_rating:
            parts.append(f"≥ {self.proxy.min_rating}★")
        if self.proxy.unrated_only:
            parts.append("Unrated")
        if self.proxy.type_filter is not None:
            parts.append(TYPE_FILTERS[self.proxy.type_filter])
        pf = self.proxy.person_filter
        if pf is not None:
            joiner = " and " if pf.mode is FilterMode.ALL else " or "
            parts.append(joiner.join(self.filter_label(k) for k in sorted(pf.ids, key=self.filter_label)))
        chips = []
        if self.proxy.mark_filter is not None:
            chips.append(names[self.proxy.mark_filter])
        if self.proxy.unrated_only:
            chips.append("Unrated")
        if self.proxy.min_rating:
            chips.append(f"★{self.proxy.min_rating}")
        if self.proxy.type_filter is not None:
            chips.append(TYPE_CHIPS_BY_FILTER[self.proxy.type_filter])
        if self.proxy.suggested_only:
            parts.append("Suggested to remove")
            chips.append("Suggested")
        if self.proxy.text_matches is not None:  # feature 010: a search's matches
            label = getattr(self, "_search_label", "Search")
            pending = getattr(self, "_search_pending", 0)
            n = len(self.proxy.text_matches)
            parts.append(f"{label} · {n} photo{'s' if n != 1 else ''}"
                         + (f" · {pending} not described yet" if pending else ""))
        if parts:
            self.status.set_filter(f"{' · '.join(parts)}\n{self.proxy.rowCount()} shown · Esc clears", tuple(chips),
                                   short=" · ".join(parts))
        else:
            self.status.set_filter(None)
        self.update_sidebar_view()

    def toggle_auto_advance(self) -> None:
        value = not self.store.get_bool("auto_advance")
        self.store.set_setting("auto_advance", "true" if value else "false")
        self.notify(f"Auto-advance {'on' if value else 'off'}", 3000)

    def undo(self) -> None:
        if self.history is None:
            return
        change = self.history.undo()
        if change is not None:
            self._reveal(change)
            self.notify(f"Undone: {self._describe(change)}", 3000)
            if self._board_dialog is not None:  # the status bar is behind the board
                self._board_dialog.last_report = f"Undone: {self._describe(change)}"
                self._board_dialog.report.setText(self._board_dialog.last_report)

    def redo(self) -> None:
        if self.history is None:
            return
        change = self.history.redo()
        if change is not None:
            self._reveal(change)
            self.notify(f"Redone: {self._describe(change)}", 3000)
            if self._board_dialog is not None:  # the status bar is behind the board
                self._board_dialog.last_report = f"Redone: {self._describe(change)}"
                self._board_dialog.report.setText(self._board_dialog.last_report)

    @staticmethod
    def _describe(change: Change) -> str:
        if isinstance(change, GroupingChange | StackChange | PeopleChange | SuggestionChange | EditChange):
            return change.label.lower()
        n = len(change.item_keys)
        what = {"mark": "mark", "rating": "rating", "restore": "restore"}[change.kind.value]
        return f"{what} on {n} photo{'s' if n != 1 else ''}"

    def _reveal(self, change: Change) -> None:
        if isinstance(change, GroupingChange | StackChange | PeopleChange | SuggestionChange | EditChange):
            return  # the selection stays where the user is
        if self.stack.currentIndex() in (LOUPE_PAGE, COMPARE_PAGE) or not change.item_keys:
            return
        if self.proxy.active:
            self.proxy.refilter()
        rows = [r for r in (self.proxy.row_of(k) for k in change.item_keys) if r is not None]
        if rows:
            self.gallery.list.select_row(min(rows))
            from PySide6.QtCore import QItemSelectionModel

            sm = self.gallery.list.selectionModel()
            for r in rows[1:]:
                sm.select(self.proxy.index(r, 0), QItemSelectionModel.SelectionFlag.Select)

    def _on_history_change(self, change: DecisionChange) -> None:
        self.rejects.recompute()  # feature 006: decisions decide who is in the section
        self.model.refresh(change.item_keys)
        self.update_counts()
        if self.proxy.active:
            self.update_filter_label()
        self.on_decisions_changed(change)

    def on_decisions_changed(self, change: DecisionChange) -> None:
        if self.gallery.list.group_rows:
            self.gallery.list.viewport().update()  # header counts
        if self.stack.currentIndex() == COMPARE_PAGE:
            self._sync_compare(change)
        self.update_photo_info()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()

    # -- finish: export + Trash (feature 009, replaces finalize and export) ----------------------

    def finish_dialog(self, scope: Any = None, focus: str = "trash", title: str = "Finish") -> Any:
        """The Finish overview (not shown yet), or None with a message.

        ``scope`` is a ``FinishScope`` (None = the whole folder); ``focus`` "export" or "trash".
        """
        if self.session is None or self.history is None:
            return None
        if self.store.read_only:
            self.notify("The catalog is read-only: finishing is not possible in this window", 4000)
            return None
        if self.grouping is None:
            self.notify("Groups are not ready yet", 2500)
            return None
        from pathlib import Path

        from laica.core.export import default_target
        from laica.core.finalize import system_trash
        from laica.core.finish import FinishScope
        from laica.ui.finish_dialog import FinishDialog

        last = self.store.get_setting("export.last_target_parent") or ""
        parent = Path(last) if last and Path(last).is_dir() else None
        store = self.store
        dialog = FinishDialog(
            self, self.session, self.history, lambda: self.grouping, self.bridge,  # type: ignore[arg-type, return-value]
            default_target(self.session.folder_path, parent),
            scope=scope if scope is not None else FinishScope.whole(self.session),
            title=title,
            trash_factory=self.trash_factory or system_trash,
            thumbnail=lambda key: self.model.thumbs.get(key),
            stack_label=self._stack_frame_label,
            stacks=lambda: list(self.stacks),
            rename_group=self.rename_group_by_id,
            on_finished=self._on_finished,
            export_on=store.get_bool("finish.export_on"),
            trash_on=store.get_bool("finish.trash_on"),
            prefix=store.get_bool("finish.prefix"),
            open_suggestions=sum(1 for e in self.rejects.entries.values() if not e.confirmed),
            remember=lambda key, on: store.set_setting(key, "true" if on else "false"),
            flat=store.get_bool("finish.flat"),
            render=self.render_crop,
        )
        dialog.focus_part(focus)
        self.registry.attach(dialog)
        self._finish_dialog = dialog
        dialog.finished.connect(lambda _code: setattr(self, "_finish_dialog", None))
        return dialog

    def render_crop(self, entry: ExportEntry, images: list[Path], part: Path) -> None:
        """Feature 017: the cropped JPEG of an exported photo, made in a decode worker process."""
        roles = [f.role for f in entry.files if f.is_image]
        self.decode_pool.run(crop_jpeg_task, list(zip(images, roles, strict=False)), entry.edit,
                             entry.orientation, part)

    def open_finish(self, scope: Any = None, focus: str = "trash", title: str = "Finish") -> Any:
        """Run the Finish overview; returns the closed dialog (None if it could not open)."""
        dialog = self.finish_dialog(scope, focus, title)
        if dialog is None:
            return None
        try:
            dialog.exec()
        finally:
            self._finish_dialog = None
        self.update_counts()
        self.model.refresh_all()
        if self.proxy.active:
            self.proxy.refilter()
        self.focus_main_view()
        if dialog.review_requested:
            self.jump_to_suggestions()
        elif dialog.show_unmarked_requested:
            self.set_mark_filter(Mark.NONE)
        return dialog

    def open_finalize(self) -> None:
        """Mod+Enter: Finish, with the Trash part focused."""
        self.open_finish(focus="trash")

    def open_export(self) -> None:
        """Mod+E: Finish, with the export part focused."""
        self.open_finish(focus="export")

    def _finish_call(self, name: str) -> None:
        dialog = self._finish_dialog
        if dialog is not None:
            getattr(dialog, name)()

    def _on_finished(self, plan: Any, result: Any) -> None:
        """Record what moved (export log, removed files), forget it in undo, rescan (research R1)."""
        if self.session is None:
            return
        folder = self.session.folder_path
        texts = []
        if plan.export is not None and result.export is not None:
            self.store.apply_export_result(folder, result.export, plan.export)
            if self.history is not None:
                self.history.drop_items(set(result.export.moved_keys))
            self.store.set_setting("export.last_target_parent", str(plan.export.target.parent))
            n = len(result.export.moved_keys)
            texts.append(f"exported {n} photo{'s' if n != 1 else ''}")
        if plan.removal is not None and result.removal is not None:
            self.store.apply_finalize_result(folder, result.removal, plan.removal)
            self.last_finalize_result = result.removal
            n = len(result.removal.removed)
            texts.append(f"removed {n} file{'s' if n != 1 else ''}")
        if texts:
            text = ", ".join(texts)
            self.notify(text[0].upper() + text[1:], 5000)
        self._rescan()
