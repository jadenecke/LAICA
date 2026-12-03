"""The sidebar's People section (feature 005, clarification: names are given in the sidebar).

A compact list of the open folder's persons and unnamed face clusters, each with a sample face
crop, its name and number of photos. The persons in the current photo are highlighted. While the
list has focus the shortcut context is P (contracts/keyboard-shortcuts.md): Enter filters, F2
names, M merges with the next row, Delete ignores, Escape goes back to the photos.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPixmap
from PySide6.QtWidgets import QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from laica.ui import theme

RowRole = Qt.ItemDataRole.UserRole + 1


@dataclass(frozen=True)
class PeopleRow:
    """One row: a person (``key`` = person id) or an unnamed cluster (``key`` = "cluster:n")."""

    key: str
    title: str  # "Anna", "Unnamed person 3", "Other faces"
    photos: int
    crop: bytes | None  # JPEG of a sample face
    suggested: int = 0  # photos where the person is only suggested
    is_person: bool = False


class PeopleList(QListWidget):
    """The list itself; the window's shortcut registry handles its keys (context P)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("peopleList")
        self.setIconSize(QSize(34, 34))
        self.setUniformItemSizes(True)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMaximumHeight(260)
        # Only by click or Shift+P: Tab and focus changes keep the photos in charge.
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)


class PeopleSection(QWidget):
    row_activated = Signal(str)  # double-click / Enter on a row: filter by it
    menu_requested = Signal(str, QPoint)  # right-click on a row: (row key, global position)

    def __init__(self) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.note = QLabel("")
        self.note.setObjectName("dim")
        self.note.setWordWrap(True)
        self.list = PeopleList()
        self.list.itemDoubleClicked.connect(lambda it: self.row_activated.emit(it.data(RowRole).key))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)
        lay.addWidget(self.note)
        lay.addWidget(self.list)
        self.rows: list[PeopleRow] = []
        self._highlight: set[str] = set()

    # -- content -------------------------------------------------------------------------

    def _context_menu(self, pos: QPoint) -> None:
        item = self.list.itemAt(pos)
        if item is None:
            return
        self.list.setCurrentItem(item)
        self.list.setFocus(Qt.FocusReason.MouseFocusReason)
        self.menu_requested.emit(item.data(RowRole).key, self.list.viewport().mapToGlobal(pos))

    def set_rows(self, rows: list[PeopleRow], note: str = "") -> None:
        current = self.current_key()
        index = self.list.currentRow()
        self.rows = rows
        self.list.blockSignals(True)
        self.list.clear()
        for row in rows:
            item = QListWidgetItem(self._text(row))
            item.setData(RowRole, row)
            if row.crop:
                img = QImage.fromData(row.crop)
                if not img.isNull():
                    item.setIcon(QIcon(QPixmap.fromImage(img)))
            if row.suggested and row.suggested == row.photos:
                item.setToolTip("Suggested by LAICA — confirm with Shift+Y")
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.list.setVisible(bool(rows))
        self.set_highlight(self._highlight)
        # The selected row stays selected; if it is gone (ignored, merged), the row now in its
        # place is, so Delete / M can be pressed again.
        if current is not None and not self.select_key(current) and rows:
            self.list.setCurrentRow(min(max(index, 0), len(rows) - 1))

    @staticmethod
    def _text(row: PeopleRow) -> str:
        photos = f"{row.photos} photo{'s' if row.photos != 1 else ''}"
        hint = " · ?" if row.suggested and row.suggested == row.photos else ""
        return f"{row.title}\n{photos}{hint}"

    def set_highlight(self, keys: set[str]) -> None:
        """Emphasise the rows of the persons in the current photo."""
        self._highlight = set(keys)
        for i in range(self.list.count()):
            item = self.list.item(i)
            row: PeopleRow = item.data(RowRole)
            on = row.key in self._highlight
            font = QFont(item.font())
            font.setBold(on)
            item.setFont(font)
            item.setForeground(QColor(theme.ACCENT if on else theme.TEXT))

    # -- selection -----------------------------------------------------------------------

    def current_row(self) -> PeopleRow | None:
        item = self.list.currentItem()
        return item.data(RowRole) if item is not None else None

    def current_key(self) -> str | None:
        row = self.current_row()
        return row.key if row is not None else None

    def select_key(self, key: str) -> bool:
        for i in range(self.list.count()):
            if self.list.item(i).data(RowRole).key == key:
                self.list.setCurrentRow(i)
                return True
        return False

    def next_row(self, key: str) -> PeopleRow | None:
        keys = [r.key for r in self.rows]
        i = keys.index(key) if key in keys else -1
        return self.rows[i + 1] if 0 <= i < len(self.rows) - 1 else None

    def has_focus_within(self) -> bool:
        return self.list.hasFocus()
