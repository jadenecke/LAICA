"""Find person or object… (Mod+F, feature 005 FR-005, feature 007 FR-012): type part of a name or
an object ("dog"), Enter filters by it, Shift+Enter adds it "together", Alt+Enter adds it "either".
Persons are matched first, objects after them.

The keys are handled by the dialog itself (a text field has focus, so the shortcut registry
stays out of the way).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QCompleter, QDialog, QLabel, QLineEdit, QVBoxLayout, QWidget

from laica.core.faces import FilterMode


def match(text: str, choices: dict[str, str]) -> str | None:
    """The key whose label best matches ``text``: exact, then prefix, then substring
    (case-insensitive); ``None`` if nothing matches."""
    t = " ".join(text.split()).casefold()
    if not t:
        return None
    labels = sorted(choices.items(), key=lambda kv: kv[1].casefold())
    for test in (lambda lab: lab == t, lambda lab: lab.startswith(t),
                 lambda lab: any(w.startswith(t) for w in lab.split()), lambda lab: t in lab):
        for key, label in labels:
            if test(label.casefold()):
                return key
    return None


def match_first(text: str, persons: dict[str, str], objects: dict[str, str]) -> str | None:
    """A matching person, else a matching object."""
    return match(text, persons) or match(text, objects)


class PersonFindDialog(QDialog):
    def __init__(self, parent: QWidget | None, choices: dict[str, str],
                 objects: dict[str, str] | None = None, describe: bool = False) -> None:
        super().__init__(parent)
        self.choices = choices  # key → label ("Anna", "Unnamed person 2")
        self.objects = objects or {}  # "obj:dog" → "dog — 12 photos"
        self.result_key: str | None = None
        self.mode: FilterMode | None = None
        self.describe = describe  # feature 010: free text searches the photos' descriptions
        self.setWindowTitle("Find person, object or description" if describe
                            else "Find person or object" if self.objects else "Find person")
        lay = QVBoxLayout(self)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Person, object, or describe the photo (English)" if describe
                                     else "Name or object …" if self.objects else "Name …")
        completer = QCompleter(sorted(choices.values(), key=str.casefold) + list(self.objects.values()))
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.edit.setCompleter(completer)
        hint = QLabel(("Enter: show this person or object, otherwise search the photos' descriptions · "
                       if describe else "Enter: show this person · ")
                      + "Shift+Enter: together with the current filter · Alt+Enter: either · Esc: cancel")
        hint.setObjectName("dim")
        hint.setWordWrap(True)
        lay.addWidget(self.edit)
        lay.addWidget(hint)
        self.edit.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            mods = event.modifiers()
            self.mode = (FilterMode.ALL if mods & Qt.KeyboardModifier.ShiftModifier
                         else FilterMode.ANY if mods & Qt.KeyboardModifier.AltModifier else None)
            self.result_key = match_first(self.edit.text(), self.choices, self.objects)
            if self.result_key is not None or (self.describe and self.edit.text().strip()):
                self.accept()  # no person or object: the text is searched in the descriptions
            return
        super().keyPressEvent(event)
