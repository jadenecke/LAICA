"""Find person… (Mod+F, feature 005 FR-005): type part of a name, Enter filters by that person,
Shift+Enter adds the person "together", Alt+Enter adds them "either".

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


class PersonFindDialog(QDialog):
    def __init__(self, parent: QWidget | None, choices: dict[str, str]) -> None:
        super().__init__(parent)
        self.choices = choices  # key → label ("Anna", "Unnamed person 2")
        self.result_key: str | None = None
        self.mode: FilterMode | None = None
        self.setWindowTitle("Find person")
        lay = QVBoxLayout(self)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Name …")
        completer = QCompleter(sorted(choices.values(), key=str.casefold))
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.edit.setCompleter(completer)
        hint = QLabel("Enter: show this person · Shift+Enter: together with the current filter · "
                      "Alt+Enter: either · Esc: cancel")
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
            self.result_key = match(self.edit.text(), self.choices)
            if self.result_key is not None:
                self.accept()
            return
        super().keyPressEvent(event)
