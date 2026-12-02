"""Inline editor for a group's name, shown over the name in the gallery (feature 003 US5).

It takes focus only when renaming starts (F2, or a double-click on the name), so culling keys
keep working otherwise. Enter, or leaving the field in any other way (a click elsewhere, Tab, a
window switch, scrolling), emits ``committed`` once if the text changed (empty text: back to the
suggested name); Esc restores the name and emits ``cancelled``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtWidgets import QLineEdit, QWidget


class GroupNameEdit(QLineEdit):
    """A group's name, editable in place (FR-035)."""

    committed = Signal(str)
    cancelled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("groupName")
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setFrame(False)
        self.setToolTip("Group name — F2 or click to rename, Enter saves, Esc cancels")
        self._full = ""
        self.group_id: str | None = None  # the group being shown
        self.editing_group: str | None = None  # the group whose name is being edited
        self._closing = False

    def full_text(self) -> str:
        return self._full

    def set_full_text(self, text: str) -> None:
        self._full = text
        if not self.hasFocus():
            self.setText(text)
            self.setCursorPosition(0)

    def start(self) -> None:
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self.selectAll()

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.editing_group = self.group_id
        self._closing = False

    def _commit(self) -> None:
        if self._closing:
            return
        self._closing = True
        text = self.text().strip()
        if text != self._full.strip():
            self.committed.emit(text)
        else:
            self.cancelled.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._commit()
            self.clearFocus()
            return
        if event.key() == Qt.Key.Key_Escape:
            self._closing = True
            self.setText(self._full)
            self.clearFocus()
            self.cancelled.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._commit()  # leaving the field keeps the new name (nothing if Enter/Esc already did)
        self.setCursorPosition(0)
