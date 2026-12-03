"""The person library (feature 005 US4): one list of persons shared by all folders.

Context B (contracts/keyboard-shortcuts.md): F2 renames, M merges the selected persons, Delete
deletes a person, Enter on a folder row opens that folder filtered to the person, Mod+Shift+Delete
clears all people data. Deleting, merging here and clearing all are confirmed and **cannot be
undone** (clarification; a library merge spans folders the undo history does not cover).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from laica.core import faces as fz
from laica.core.models import ExampleFace

if TYPE_CHECKING:
    from laica.ui.people import PeopleController

PersonRole = Qt.ItemDataRole.UserRole + 1
FolderRole = Qt.ItemDataRole.UserRole + 2


class PersonLibraryDialog(QDialog):
    shortcut_context = "B"

    def __init__(self, parent: QWidget, people: PeopleController) -> None:
        super().__init__(parent)
        self.people = people
        self.window_ = parent
        self.open_folder: tuple[str, str] | None = None  # (folder, person id) to open after closing
        self.last_report = ""
        self.last_data = ""
        self.setWindowTitle("Person library")
        self.setModal(True)
        self.resize(620, 460)
        lay = QVBoxLayout(self)
        intro = QLabel("People LAICA found or you named, shared by all folders (“Unnamed person …” until you "
                       "rename them). Their data stays on this computer.")
        intro.setObjectName("dim")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        row = QHBoxLayout()
        self.persons = QListWidget()
        self.persons.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.persons.setIconSize(self.persons.iconSize() * 2)
        self.persons.currentItemChanged.connect(lambda *_: self._show_folders())
        self.folders = QListWidget()
        self.folders.itemDoubleClicked.connect(lambda _it: self.open_current_folder())
        row.addWidget(self.persons, 3)
        row.addWidget(self.folders, 2)
        lay.addLayout(row, 1)
        self.report = QLabel("")
        self.report.setObjectName("dim")
        self.report.setWordWrap(True)
        lay.addWidget(self.report)
        buttons = QHBoxLayout()
        for text, slot in (("Rename  F2", self.rename_current), ("Merge  M", self.merge_selected),
                           ("Stored data…  I", self.show_data),
                           ("Delete…  Del", self.delete_current), ("Clear all people data…", self.clear_all)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(slot)
            buttons.addWidget(b)
        buttons.addStretch(1)
        close = QPushButton("Close  Esc")
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self.rebuild()
        self.persons.setFocus()

    # -- content -------------------------------------------------------------------------

    def rebuild(self) -> None:
        current = self.current_person()
        counts = self.people.store.face_counts()
        self.persons.clear()
        for p in self.people.store.persons():
            n = counts.get(p.id, 0)
            folders = len(self.people.store.person_folders(p.id))
            item = QListWidgetItem(f"{p.name}\n{n} face{'s' if n != 1 else ''} · {folders} folder"
                                   f"{'s' if folders != 1 else ''}")
            item.setData(PersonRole, p.id)
            crop = self._sample(p.id)
            if crop:
                img = QImage.fromData(crop)
                if not img.isNull():
                    item.setIcon(QIcon(QPixmap.fromImage(img)))
            self.persons.addItem(item)
        if self.persons.count():
            target = 0
            for i in range(self.persons.count()):
                if self.persons.item(i).data(PersonRole) == current:
                    target = i
            self.persons.setCurrentRow(target)
        self._show_folders()

    def _sample(self, pid: str) -> bytes | None:
        """A face crop from the open folder if the person is in it, else none (placeholder)."""
        faces = sorted(self.people.faces_of(pid), key=lambda f: -f.score)
        return next((f.crop for f in faces if f.crop), None)

    def _show_folders(self) -> None:
        self.folders.clear()
        pid = self.current_person()
        if pid is None:
            return
        for folder, n in self.people.store.person_folders(pid):
            item = QListWidgetItem(f"{folder}\n{n} photo{'s' if n != 1 else ''}")
            item.setData(FolderRole, folder)
            self.folders.addItem(item)

    def current_person(self) -> str | None:
        item = self.persons.currentItem()
        return item.data(PersonRole) if item is not None else None

    def selected_persons(self) -> list[str]:
        return [it.data(PersonRole) for it in self.persons.selectedItems()]

    # -- actions (context B) -------------------------------------------------------------

    def _confirm(self, title: str, text: str) -> bool:
        confirm = getattr(self.window_, "_confirm", None)
        return bool(confirm(title, text)) if confirm is not None else False

    def rename_current(self) -> None:
        pid = self.current_person()
        if pid is None:
            return
        prompt = getattr(self.window_, "_name_prompt", None)
        current = self.people.label(pid)
        name = prompt("" if fz.is_auto_name(current) else current) if prompt is not None else None
        if not name:
            return
        existing = self.people.store.person_by_name(name)
        if existing is not None and existing.id != pid:
            self._merge(existing.id, [pid])
            return
        person = next((p for p in self.people.store.persons() if p.id == pid), None)
        if person is not None:
            store = self.people.store
            # Undoable when a folder is open; otherwise saved directly. Either way the write is
            # finished before the list is read again (it used to show the old name).
            if not self.people.apply(fz.rename_person(person, name)):
                self.people.sync(lambda: store.save_persons([type(person)(pid, name)]))
                self.people.persons[pid] = type(person)(pid, name)
            self.people.sync(lambda: None)
            self.last_report = f"Renamed to {name}"
            self.report.setText(self.last_report)
        self.rebuild()

    def merge_selected(self) -> None:
        pids = self.selected_persons()
        if len(pids) < 2:
            self.report.setText("Select two or more persons (Shift / Mod + click) to merge them.")
            return
        keep = self.current_person() or pids[0]
        self._merge(keep, [p for p in pids if p != keep])

    def _merge(self, keep: str, others: list[str]) -> None:
        names = ", ".join(self.people.label(p) for p in others)
        if not self._confirm("Merge persons?", f"{names} will be merged into {self.people.label(keep)} in all "
                             "folders. This cannot be undone."):
            return
        store = self.people.store
        examples = store.examples()
        pool: list[ExampleFace] = [e for pid in (keep, *others) for e in examples.get(pid, [])]
        unique = list({e.vector: e for e in pool}.values())
        chosen = [ExampleFace(keep, e.vector, e.year, e.source) for e in fz.stored_examples(unique)]
        moved = 0
        for other in others:
            moved += self.people.sync(lambda other=other: store.merge_person(keep, other, chosen))
        self.people.reload_library()
        self.last_report = f"Merged into {self.people.label(keep)} ({moved} faces)"
        self.report.setText(self.last_report)
        self.rebuild()

    def delete_current(self) -> None:
        pid = self.current_person()
        if pid is None:
            return
        folders = self.people.store.person_folders(pid)
        faces = self.people.store.face_counts().get(pid, 0)
        name = self.people.label(pid)
        if not self._confirm(f"Delete {name}?",
                             f"{name}, the face data that identifies them ({faces} faces in {len(folders)} "
                             "folders) and their example faces are removed from this computer. The photos "
                             "are not touched. This cannot be undone."):
            return
        store = self.people.store
        counts = self.people.sync(lambda: store.delete_person(pid))
        self.people.drop_person(pid)
        self.last_report = f"{name} deleted ({counts['faces']} faces in {counts['folders']} folders removed)"
        self.report.setText(self.last_report)
        self.rebuild()

    def clear_all(self) -> None:
        if not self._confirm("Clear all people data?",
                             "All persons, all faces of all folders and all example faces are removed from "
                             "this computer. The photos are not touched. This cannot be undone."):
            return
        store = self.people.store
        counts = self.people.sync(store.clear_all)
        self.people.clear_everything()
        self.last_report = f"{counts['persons']} persons and {counts['faces']} faces removed"
        self.report.setText(self.last_report)
        self.rebuild()

    def show_data(self) -> None:
        """Everything stored about the selected person (not the photos they are in)."""
        pid = self.current_person()
        if pid is None:
            return
        from laica.ui.person_data import PersonDataDialog, person_report

        store = self.people.store
        text = person_report(self.people.sync(lambda: store.person_record(pid)))
        self.last_data = text
        if getattr(self.window_, "_confirm_override", None) is not None:  # tests: no modal dialog
            return
        PersonDataDialog(self, self.people.label(pid), text).exec()

    def open_current_folder(self) -> None:
        item = self.folders.currentItem()
        pid = self.current_person()
        if item is None or pid is None:
            return
        self.open_folder = (item.data(FolderRole), pid)
        self.accept()
