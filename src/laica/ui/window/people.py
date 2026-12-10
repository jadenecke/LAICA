"""People (feature 005) — part of the main window (split from main_window.py, feature 008)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QMenu,
)

from laica.core.faces import FilterMode, PersonFilter, is_auto_name
from laica.core.subjects import TOKEN
from laica.ui.people_board import PeopleBoardDialog
from laica.ui.people_section import PeopleRow
from laica.ui.window.base import WindowBase
from laica.ui.window.common import (
    LOUPE_PAGE,
)


class PeopleMixin(WindowBase):
    # -- people (feature 005) ------------------------------------------------------------------

    def ask_face_consent(self) -> bool:
        """The one-time explanation (FR-018a); the answer is stored. ``False`` if declined."""
        asked = self._consent_override is None
        if not asked:
            allowed = bool(self._consent_override)
        else:
            from laica.ui.face_consent import FaceConsentDialog

            dialog = FaceConsentDialog(self)
            self.registry.attach(dialog)
            allowed = dialog.exec() == FaceConsentDialog.DialogCode.Accepted
        self.people.store.set_setting("faces.consent", "given" if allowed else "declined")
        if not allowed:
            self.people.store.set_setting("faces.enabled", "false")
            if asked:
                self.notify("Face recognition is off (the People menu switches it on)", 4000)
        self._refresh_people()
        return allowed

    def _persons_of(self, key: str) -> set[str]:
        """Who is in the photo — for a closed stack, in any of its frames (FR-007)."""
        st = self.model.stack_of(key)
        if st is not None and st.id not in self.model.open_stacks:
            out: set[str] = set()
            for k in st.members:
                out |= self.people.persons_in(k)
            return out
        return self.people.persons_in(key)

    def _present_of(self, key: str) -> set[str]:
        """Who and what is in the photo — persons and named objects (``obj:<name>``, feature 007);
        for a closed stack, in any of its frames (contracts/subject-rules.md §5)."""
        out = self._persons_of(key)
        st = self.model.stack_of(key)
        if st is not None and st.id not in self.model.open_stacks:
            for k in st.members:
                out |= self.subjects.tokens(k)
        else:
            out |= self.subjects.tokens(key)
        return out

    def filter_label(self, key: str) -> str:
        """A person's name, or an object's name for ``obj:`` filter keys."""
        return key[len(TOKEN):] if key.startswith(TOKEN) else self.people.label(key)

    def _people_badge(self, key: str) -> tuple[int, bool]:
        """(named persons in the photo or its closed stack, all of them only suggested?)"""
        persons = self._persons_of(key)
        named = {k for k in persons if not k.startswith("cluster:")}
        if not named:
            return (0, False)
        st = self.model.stack_of(key)
        members = st.members if st is not None and st.id not in self.model.open_stacks else (key,)
        firm: set[str] = set()
        for k in members:
            firm |= self.people.persons_in(k) - self.people.suggested_only.get(k, set())
        return (len(named), not (named & firm))

    def _units(self, items: set[str]) -> int:
        """Photos counted once per stack (feature 004)."""
        return len({(st.id if (st := self.model.stack_of(k)) is not None else k) for k in items})

    def _refresh_people(self) -> None:
        """People section rows, highlight, filter and badges after any people change."""
        pc = self.people
        if not pc.store.enabled:
            self.sidebar.people.set_rows([], "Face recognition is off (People menu)")
        elif pc.store.consent != "given":
            self.sidebar.people.set_rows([], "Faces are found after you allow it once")
        else:
            rows = self._people_rows()
            note = "Finding faces …" if pc.busy else ("" if rows else "No faces found")
            self.sidebar.people.set_rows(rows, note)
        self._highlight_people()
        if self._board_dialog is not None:
            self._board_dialog.rebuild()
        if self.proxy.person_filter is not None:
            self._apply_filter(self.proxy.refilter)
        self.model.refresh_all()

    def _people_rows(self) -> list[PeopleRow]:
        pc = self.people
        by_key: dict[str, set[str]] = {}
        suggested: dict[str, set[str]] = {}
        for item, keys in pc.item_persons.items():
            for k in keys:
                by_key.setdefault(k, set()).add(item)
        for item, keys in pc.suggested_only.items():
            for k in keys:
                suggested.setdefault(k, set()).add(item)

        def crop(key: str) -> bytes | None:
            faces = sorted(pc.faces_of(key), key=lambda f: -f.score)
            return next((f.crop for f in faces if f.crop), None)

        persons = [PeopleRow(pid, pc.persons[pid].name, self._units(items), crop(pid),
                             self._units(suggested.get(pid, set())), True)
                   for pid, items in by_key.items() if pid in pc.persons]
        persons.sort(key=lambda r: (-r.photos, r.title.casefold()))
        clusters = [PeopleRow(key, pc.label(key), self._units(items), crop(key))
                    for key, items in by_key.items() if key.startswith("cluster:")]
        clusters.sort(key=lambda r: int(r.key.split(":")[1]))
        return persons + clusters

    def _highlight_people(self) -> None:
        it = self.shown_item()
        self.sidebar.people.set_highlight(self.people.persons_in(it.base_key) if it is not None else set())

    def focus_people(self) -> None:
        if not self.sidebar_on:
            self.set_sidebar_visible(True)
        lst = self.sidebar.people.list
        if lst.count() == 0:
            self.notify("No people found in this folder yet", 2500)
            return
        if lst.currentRow() < 0:
            lst.setCurrentRow(0)
        lst.setFocus()
        self.update_key_hints()

    def leave_people(self) -> None:
        self.focus_main_view()
        self.update_key_hints()

    def filter_by_person(self, key: str | None = None, mode: FilterMode | None = None) -> None:
        """Show only photos with the person (Enter); Shift+Enter / Alt+Enter add a person to the
        filter as "together" / "either" (FR-005)."""
        key = key or self.sidebar.people.current_key()
        if key is None:
            return
        current = self.proxy.person_filter
        new = current.with_person(key, mode) if mode is not None and current is not None \
            else PersonFilter(frozenset({key}), mode or FilterMode.ALL)
        self._set_person_filter(new)

    def _set_person_filter(self, flt: PersonFilter | None) -> None:
        self._apply_filter(lambda: self.proxy.set_person_filter(flt))
        if flt is not None:
            self._last_person_filter = flt
            joiner = " and " if flt.mode is FilterMode.ALL else " or "
            names = joiner.join(self.filter_label(k) for k in sorted(flt.ids, key=self.filter_label))
            self.notify(f"Photos with {names} · {self.proxy.rowCount()} shown", 2500)

    def toggle_person_filter(self) -> None:
        if self.proxy.person_filter is not None:
            self._set_person_filter(None)
        elif self._last_person_filter is not None:
            self._set_person_filter(self._last_person_filter)
        else:
            self.notify(f"Choose a person first ({self.registry.action('people.find').shortcut_label()})", 2500)

    def name_person(self) -> None:
        """F2 in the People list: name a cluster (new or existing person) or rename a person."""
        row = self.sidebar.people.current_row()
        if row is None:
            return
        name = self._name_prompt(row.title if row.is_person and not is_auto_name(row.title) else "")
        if not name:
            return
        self._people_message(lambda: self.people.name(row.key, name))

    def _name_prompt(self, current: str) -> str | None:
        """Ask for a name (tests set ``_name_override``)."""
        override = getattr(self, "_name_override", None)
        if override is not None:
            return str(override)
        from PySide6.QtWidgets import QCompleter, QInputDialog, QLineEdit

        dialog = QInputDialog(self)
        dialog.setWindowTitle("Name person")
        dialog.setLabelText("Name (an existing name adds these faces to that person):")
        dialog.setTextValue(current)
        edit = dialog.findChild(QLineEdit)
        if edit is not None:
            edit.setCompleter(QCompleter(sorted(p.name for p in self.people.persons.values())))
        if dialog.exec() != QInputDialog.DialogCode.Accepted:
            return None
        return dialog.textValue().strip() or None

    def _people_message(self, fn: Callable[[], str]) -> None:
        try:
            message = fn()
        except ValueError as exc:
            self.notify(str(exc), 3000)
            return
        undo = self.registry.action("edit.undo").shortcut_label()
        self.notify(f"{message} ({undo} undoes)", 3000)

    def merge_person_next(self) -> None:
        sec = self.sidebar.people
        row = sec.current_row()
        nxt = sec.next_row(row.key) if row is not None else None
        if row is None or nxt is None:
            self.notify("No next person to merge with", 2000)
            return
        self._people_message(lambda: self.people.merge(nxt.key, row.key))

    def merge_people(self, keys: list[str], into: str) -> None:
        """Rows dragged onto another row, or several selected rows: one person (undoable)."""
        self._people_message(lambda: self.people.merge_many(keys, into))

    def merge_selected_people(self) -> None:
        """Shift+M / right-click: the selected rows become one person (the current row's, unless
        only another one has a real name)."""
        sec = self.sidebar.people
        keys = sec.selected_keys()
        into = sec.current_key() if sec.current_key() in keys else (keys[0] if keys else None)
        if into is None or len(keys) < 2:
            self.notify("Select two or more people (Mod / Shift + click) to merge them", 2500)
            return
        self.merge_people([k for k in keys if k != into], into)

    def ignore_person_row(self) -> None:
        row = self.sidebar.people.current_row()
        if row is not None:
            self._people_message(lambda: self.people.ignore(row.key))

    def _face_frames(self, key: str) -> list[tuple[int, tuple[float, float, float, float], str, str]]:
        pc = self.people
        out = []
        for f in pc.faces_in_photo(key):
            if f.state.value == "IGNORED":
                continue
            label = pc.label(f.person_id) if f.person_id else (pc.label(pc.cluster_of[f.id]) if f.id in pc.cluster_of
                                                                else "+")
            out.append((f.id, f.box, label, f.state.value))
        return out

    def _face_menu(self, face_id: int, global_pos: Any) -> None:
        """A face frame was clicked: name, confirm, not this person, ignore (US5)."""
        face = self.people.faces.get(face_id)
        if face is None:
            return
        menu = QMenu(self)
        name = menu.addAction("Name…")
        confirm = menu.addAction("Confirm") if face.state.value == "SUGGESTED" else None
        reject = menu.addAction("Not this person") if face.state.value == "SUGGESTED" else None
        ignore = menu.addAction("Ignore this face")
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        actions = {id(name): "name", id(ignore): "ignore"}
        if confirm is not None and reject is not None:
            actions.update({id(confirm): "confirm", id(reject): "reject"})
        self.face_action(face_id, actions.get(id(chosen), "ignore"))

    def face_action(self, face_id: int, action: str) -> None:
        """One face: name (prompt), confirm, reject, ignore — undoable."""
        from laica.core import faces as fz

        pc = self.people
        face = pc.faces.get(face_id)
        if face is None:
            return
        if action == "confirm":
            pc.confirm([face])
        elif action == "reject":
            pc.reject([face])
        elif action == "ignore":
            pc.apply(fz.ignore_faces([face], True))
        elif action == "name":
            current = pc.label(face.person_id) if face.person_id else ""
            name = self._name_prompt(current)
            if not name:
                return
            existing = next((p for p in pc.persons.values() if p.name.casefold() == name.casefold()), None)
            person = existing or pc.store.new_person(name)
            pc.apply(fz.name_faces([face], person, new=existing is None))
        self.loupe.update()

    def _board_call(self, name: str) -> None:
        dialog = self._board_dialog
        if dialog is not None:
            getattr(dialog, name)()

    def open_people_board(self, scope: str = "folder") -> None:
        """Mod+Shift+M / Mod+Shift+P: the People window, on "This folder" (context S) or on
        "All folders" (the person library, context B); V switches inside."""
        from laica.ui.people_board import FOLDER

        if scope == FOLDER and not self.people.faces:
            scope = "library"
            if not self.people.persons and not self.people.store.persons():
                self.notify("No people found yet", 2500)
                return
        dialog = PeopleBoardDialog(self, self.people, self._name_prompt, self._menu_add, scope=scope)
        self.registry.attach(dialog)
        self._board_dialog = dialog
        self._library_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._board_dialog = None
            self._library_dialog = None
        if dialog.open_folder is not None:
            folder, pid = dialog.open_folder
            self._pending_person_filter = pid
            self.open_folder(Path(folder))
        self._refresh_people()

    def _library_call(self, name: str) -> None:
        dialog = self._library_dialog
        if dialog is not None:
            getattr(dialog, name)()

    def object_choices(self) -> dict[str, str]:
        """Named objects in the folder as find choices: ``obj:dog`` → "dog — 12 photos" (feature 007)."""
        counts: dict[str, int] = {}
        for it in self.model.items:
            if self.model.is_hidden_frame(it.base_key):
                continue
            for token in self._present_of(it.base_key):
                if token.startswith(TOKEN):
                    counts[token] = counts.get(token, 0) + 1
        return {t: f"{t[len(TOKEN):]} — {n} photo{'s' if n != 1 else ''}"
                for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))}

    def find_person(self) -> None:
        """Mod+F: type part of a name or an object (FR-005; feature 007 FR-012)."""
        choices = {k: self.people.label(k) for keys in self.people.item_persons.values() for k in keys}
        choices.update({pid: p.name for pid, p in self.people.persons.items()})
        objects = self.object_choices()
        describe = self.descriptions.enabled  # feature 010: free text searches the descriptions
        if not choices and not objects and not describe:
            self.notify("No people or objects found in this folder yet", 2500)
            return
        override = getattr(self, "_find_override", None)
        text = ""
        if override is not None:
            from laica.ui.person_find import match_first

            text, mode = override
            key = match_first(text, choices, objects)
        else:
            from laica.ui.person_find import PersonFindDialog

            dialog = PersonFindDialog(self, choices, objects, describe=describe)
            if dialog.exec() != PersonFindDialog.DialogCode.Accepted:
                return
            key, mode, text = dialog.result_key, dialog.mode, dialog.edit.text()
        if key is None:
            if " ".join(text.split()):
                self.text_search(text)  # Enter on free text: a text search (feature 010)
            else:
                self.notify("No person or object with that name", 2000)
            return
        self.filter_by_person(key, mode)

    def _current_key(self) -> str | None:
        return self.loupe.key if self.stack.currentIndex() == LOUPE_PAGE else self.gallery.list.current_key()

    def confirm_people_here(self) -> None:
        """Y: the suggested names in the current photo become confirmed (US3)."""
        key = self._current_key()
        faces = [f for f in self.people.faces_in_photo(key)] if key else []
        n = self.people.confirm(faces)
        self.notify(f"{n} name{'s' if n != 1 else ''} confirmed" if n else "No suggested name in this photo", 2500)

    def confirm_person_all(self, pid: str | None = None) -> None:
        """Shift+Y: all suggestions of a person (the selected People row, else the person suggested
        in the current photo) in one undoable step."""
        if pid is None and self.sidebar.people.has_focus_within():
            pid = self.sidebar.people.current_key()
        if pid is None or pid not in self.people.persons:
            key = self._current_key()
            suggested = [f.person_id for f in self.people.faces_in_photo(key) if f.state.value == "SUGGESTED"] \
                if key else []
            pid = suggested[0] if suggested else None
        if pid is None:
            self.notify("No suggested person here", 2000)
            return
        faces = [f for f in self.people.faces_of(pid) if f.state.value == "SUGGESTED"]
        n = self.people.confirm(faces)
        self.notify(f"{n} suggestion{'s' if n != 1 else ''} of {self.people.label(pid)} confirmed", 2500)

    def reject_people_here(self) -> None:
        """Not this person: the suggested names in the current photo are rejected and remembered."""
        key = self._current_key()
        n = self.people.reject(self.people.faces_in_photo(key)) if key else 0
        self.notify(f"{n} suggestion{'s' if n != 1 else ''} rejected" if n else "No suggested name in this photo",
                    2500)

    def toggle_face_frames(self) -> None:
        """Shift+F in the large view (US5)."""
        self.loupe.show_faces = not self.loupe.show_faces
        self.loupe.update()
        self.notify("Frames shown" if self.loupe.show_faces else "Frames hidden", 1500)

    def toggle_subjects_enabled(self) -> None:
        """Subject and object recognition on / off (feature 007, FR-014)."""
        self.set_subjects_enabled(not self.subjects.enabled)

    def set_subjects_enabled(self, on: bool) -> None:
        if on == self.subjects.enabled:
            return
        self.store.set_setting("subjects.enabled", "true" if on else "false")
        self.subjects.reload_settings()
        self.rejects.recompute()
        self.request_regroup()
        self.update_sidebar_subjects()
        self.loupe.update()
        if on:
            self.subjects.start()
        self.notify("Subject and object recognition " + ("on" if on else "off"), 2000)

    def set_descriptions_enabled(self, on: bool) -> None:
        """Feature 010: describing photos on / off (Settings ▸ AI and people)."""
        self.store.set_setting("descriptions.enabled", "true" if on else "false")
        self.descriptions.reload_settings()
        if not on and self.proxy.text_matches is not None:
            self._apply_filter(lambda: self.proxy.set_text_matches(None))
            self.descriptions.clear_search()
        if self.grouping is not None:
            self.show_grouping(self.grouping)
        self.update_sidebar_description()
        if on:
            self.descriptions.start()

    def open_person_library(self) -> None:
        """Mod+Shift+P: the People window on "All folders" (the person library)."""
        self.open_people_board("library")

    def clear_folder_faces(self) -> None:
        """Remove the faces found in this folder (not undoable; persons keep their examples)."""
        if self.session is None or self.people.folder is None:
            return
        if not self._confirm("Clear face data of this folder?",
                             "All faces LAICA found in this folder are removed from this computer. Named "
                             "persons stay in the library. This cannot be undone."):
            return
        folder, store = self.people.folder, self.people.store
        n = self._persist_queue.submit(lambda: store.clear_folder(folder)).result()  # after queued edits
        self.people.drop_folder()
        self.notify(f"Face data of this folder cleared ({n} faces)", 3000)

    def clear_all_people(self) -> None:
        """Settings / library: remove all persons and faces (confirmed, not undoable)."""
        if not self._confirm("Clear all people data?",
                             "All persons, all faces of all folders and all example faces are removed from "
                             "this computer. The photos are not touched. This cannot be undone."):
            return
        store = self.people.store
        counts = self.people.sync(store.clear_all)
        self.people.clear_everything()
        self.notify(f"{counts['persons']} persons and {counts['faces']} faces removed", 4000)

    def toggle_faces_enabled(self) -> None:
        store = self.people.store
        if store.enabled:
            store.set_setting("faces.enabled", "false")
            self.notify("Face recognition off — existing people data is kept until you clear it", 3500)
        else:
            store.set_setting("faces.enabled", "true")
            if store.consent != "given":
                store.set_setting("faces.consent", "unknown")
                self.people._asked = False  # noqa: SLF001
            self.notify("Face recognition on", 2000)
            self.people.start()
        self._refresh_people()

    def _confirm(self, title: str, text: str) -> bool:
        override = getattr(self, "_confirm_override", None)
        if override is not None:
            return bool(override)
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox(QMessageBox.Icon.Warning, title, text,
                          QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Ok, self)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return box.exec() == QMessageBox.StandardButton.Ok
