"""Decisions, filters and finalize — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from laica.core.faces import FilterMode
from laica.core.history import mark_change
from laica.core.models import (
    DecisionChange,
    GroupingChange,
    Mark,
    PeopleChange,
    StackChange,
    SuggestionChange,
)
from laica.ui.gallery_model import (
    TYPE_FILTERS,
)
from laica.ui.window.common import (
    COMPARE_PAGE,
    LOUPE_PAGE,
    TYPE_CHIPS_BY_FILTER,
    TYPE_FILTER_BY_CHIP,
)

if TYPE_CHECKING:
    from laica.ui.main_window import MainWindow


class DecisionsMixin:
    # -- decisions (US2) -----------------------------------------------------------------

    def decision_targets(self: MainWindow) -> list[str]:
        if self.stack.currentIndex() == LOUPE_PAGE:
            key = self.loupe_key()
            return self.expand_closed_stacks([key]) if key else []
        keys = self.gallery.list.selected_keys()
        if not keys:
            cur = self.gallery.list.current_key()
            keys = [cur] if cur else []
        return self.expand_closed_stacks(keys)

    def expand_closed_stacks(self: MainWindow, keys: list[str]) -> list[str]:
        """A closed stack's tile stands for all its frames (feature 004, FR-010)."""
        out: dict[str, None] = {}
        for k in keys:
            st = self.model.stack_of(k)
            if st is not None and st.id not in self.model.open_stacks:
                out.update(dict.fromkeys(st.members))
            else:
                out[k] = None
        return list(out)

    def loupe_key(self: MainWindow) -> str | None:
        return self.loupe.key

    def set_mark(self: MainWindow, mark: Mark) -> None:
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

    def after_decision(self: MainWindow, keys: list[str], base_row: int | None, advance: bool) -> None:
        """Keep the selection sensible after a decision (filters, auto-advance)."""
        if self.stack.currentIndex() == LOUPE_PAGE:
            if advance:
                self.loupe_step(+1)
            return
        lst = self.gallery.list
        current = lst.current_key()
        if self.proxy.active:
            self.proxy.refilter()
        if base_row is None:
            return
        still_visible = current is not None and self.proxy.row_of(current) is not None
        if advance:
            row = (self.proxy.row_of(current) + 1) if still_visible and current else base_row
        elif not still_visible:
            row = base_row
        else:
            return
        row = min(row, self.proxy.rowCount() - 1)
        if row >= 0:
            lst.select_row(row)

    # -- filters (FR-019) ------------------------------------------------------------------

    def set_mark_filter(self: MainWindow, mark: Mark | None) -> None:
        self._apply_filter(lambda: self.proxy.set_mark_filter(mark))

    def set_min_rating(self: MainWindow, rating: int) -> None:
        self._apply_filter(lambda: self.proxy.set_min_rating(rating))

    def set_unrated_only(self: MainWindow, on: bool) -> None:
        self._apply_filter(lambda: self.proxy.set_unrated_only(on))

    def set_type_filter(self: MainWindow, name: str | None) -> None:
        """Mod+5…Mod+8 (feature 004, FR-019): composites / brackets / panoramas / plain photos;
        the same key (or chip) again switches the type filter off."""
        if name == self.proxy.type_filter:
            name = None
        self._apply_filter(lambda: self.proxy.set_type_filter(name))

    def jump_stack(self: MainWindow, step: int) -> None:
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

    def clear_filters(self: MainWindow) -> None:
        if not self.proxy.active:
            st = self._open_stack_here()
            if st is not None:  # Escape without a filter closes the open stack
                self.close_stack(st)
            return
        self._apply_filter(self.proxy.clear_filters)

    def on_filter_chip(self: MainWindow, name: str) -> None:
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

    def _apply_filter(self: MainWindow, change: Callable[[], None]) -> None:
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

    def update_filter_label(self: MainWindow) -> None:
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
        if parts:
            self.status.set_filter(f"{' · '.join(parts)}\n{self.proxy.rowCount()} shown · Esc clears", tuple(chips),
                                   short=" · ".join(parts))
        else:
            self.status.set_filter(None)
        self.update_sidebar_view()

    def toggle_auto_advance(self: MainWindow) -> None:
        value = not self.store.get_bool("auto_advance")
        self.store.set_setting("auto_advance", "true" if value else "false")
        self.notify(f"Auto-advance {'on' if value else 'off'}", 3000)

    def undo(self: MainWindow) -> None:
        if self.history is None:
            return
        change = self.history.undo()
        if change is not None:
            self._reveal(change)
            self.notify(f"Undone: {self._describe(change)}", 3000)
            if self._board_dialog is not None:  # the status bar is behind the board
                self._board_dialog.last_report = f"Undone: {self._describe(change)}"
                self._board_dialog.report.setText(self._board_dialog.last_report)

    def redo(self: MainWindow) -> None:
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
    def _describe(change: DecisionChange | GroupingChange | StackChange | PeopleChange | SuggestionChange) -> str:
        if isinstance(change, GroupingChange | StackChange | PeopleChange | SuggestionChange):
            return change.label.lower()
        n = len(change.item_keys)
        what = {"mark": "mark", "rating": "rating", "restore": "restore"}[change.kind.value]
        return f"{what} on {n} photo{'s' if n != 1 else ''}"

    def _reveal(self: MainWindow, change: DecisionChange | GroupingChange | StackChange | PeopleChange | SuggestionChange) -> None:
        if isinstance(change, GroupingChange | StackChange | PeopleChange | SuggestionChange):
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

    def _on_history_change(self: MainWindow, change: DecisionChange) -> None:
        self.rejects.recompute()  # feature 006: decisions decide who is in the section
        self.model.refresh(change.item_keys)
        self.update_counts()
        if self.proxy.active:
            self.update_filter_label()
        self.on_decisions_changed(change)

    def on_decisions_changed(self: MainWindow, change: DecisionChange) -> None:
        if self.gallery.list.group_rows:
            self.gallery.list.viewport().update()  # header counts
        if self.stack.currentIndex() == COMPARE_PAGE:
            self._sync_compare(change)
        self.update_photo_info()
        if self.stack.currentIndex() == LOUPE_PAGE:
            self.loupe.update()

    # -- finalize (US5) ------------------------------------------------------------------

    def open_finalize(self: MainWindow) -> None:
        if self.session is None or self.history is None or self.store.read_only:
            return
        from laica.core.finalize import system_trash
        from laica.ui.finalize_dialog import FinalizeDialog

        dialog = FinalizeDialog(
            self, self.session, self.history, self.trash_factory or system_trash,
            lambda key: self.model.thumbs.get(key), self.bridge, self._stack_frame_label,
            open_suggestions=sum(1 for e in self.rejects.entries.values() if not e.confirmed),
        )
        dialog.suppress_result_dialog = not self.show_finalize_results
        self.registry.attach(dialog)
        self._finalize_dialog = dialog
        try:
            accepted = dialog.exec() == FinalizeDialog.DialogCode.Accepted
        finally:
            self._finalize_dialog = None
        if accepted and dialog.result is not None:
            self.store.apply_finalize_result(self.session.folder_path, dialog.result, dialog.plan)
            self.last_finalize_result = dialog.result
            self._rescan()
        finished = accepted and dialog.finished_without_removal
        self.update_counts()
        self.model.refresh_all()
        if self.proxy.active:
            self.proxy.refilter()
        self.focus_main_view()
        if dialog.review_requested:
            self.jump_to_suggestions()
        if finished:  # feature 008: nothing was rejected; no file was touched
            self.notify("Culling finished — nothing removed", 4000)
            if self._offer_export("Export the kept photos now?"):
                self.open_export()

    def _offer_export(self: MainWindow, text: str) -> bool:
        """Yes (Enter) / No (Esc) after finishing; tests answer with ``_export_offer_override``."""
        override = getattr(self, "_export_offer_override", None)
        if override is not None:
            return bool(override(text))
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox(QMessageBox.Icon.Question, "Culling finished", text,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setInformativeText("Nothing was removed. The export moves the kept photos into one folder per "
                               "group, after its own overview.")
        box.setDefaultButton(QMessageBox.StandardButton.Yes)
        box.setEscapeButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes
