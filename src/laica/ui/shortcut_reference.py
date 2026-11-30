"""Searchable list of every keyboard shortcut (US1, FR-002–FR-005, research H1).

The list is built from the action registry each time it is shown or the active view changes,
so it cannot disagree with the keys that really work. It is a separate, non-modal window: it can
stay open next to the photos, and typing in its search field never triggers a culling action
(the registry ignores key presses outside the main window and while a text field has focus).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QKeyEvent
from PySide6.QtWidgets import (
    QHeaderView,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from laica.ui import theme
from laica.ui.shortcuts import ALL_CONTEXTS, CONTEXT_TITLES, Action, ActionRegistry, Chord

EVERYWHERE = "Everywhere"

# Typed spellings of key names that differ from the registry's names.
_KEY_ALIASES = {
    "Plus": ("+", "=", "plus"), "Minus": ("-", "−", "minus"), "Question": ("?",), "Slash": ("/",),
    "Escape": ("esc", "escape"), "Enter": ("enter", "return"), "Comma": (",",),
    "Left": ("←", "left"), "Right": ("→", "right"), "Up": ("↑", "up"), "Down": ("↓", "down"),
    "PageUp": ("pgup", "pageup"), "PageDown": ("pgdn", "pagedown"), "Space": ("space",),
}


def _key_names(key: str) -> set[str]:
    return {key.lower(), *_KEY_ALIASES.get(key, ())}


def _spellings(ch: Chord) -> set[str]:
    """Every way a user may type this chord, lower-case."""
    mods_variants: list[list[str]] = [[]]
    if ch.mod:
        mods_variants = [["mod"], ["ctrl"], ["cmd"], ["⌘"]]
    out: set[str] = {ch.label().lower()}
    for mods in mods_variants:
        for key in _key_names(ch.key):
            parts = [*(["meta"] if ch.meta else []), *mods, *(["shift"] if ch.shift else []),
                     *(["alt"] if ch.alt else []), key]
            out.add("+".join(parts))
    return out


@dataclass(frozen=True)
class ReferenceRow:
    action_id: str
    title: str
    keys: str
    group: str  # the context it applies to, e.g. "Gallery" or "Everywhere"
    search_text: str
    bare_keys: frozenset[str]  # unmodified key names, for single-character searches


class ShortcutReference(QWidget):
    def __init__(self, registry: ActionRegistry, context_provider: Callable[[], list[str]],
                 parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.registry = registry
        self.context_provider = context_provider
        self.setWindowTitle("Keyboard Shortcuts — LAICA")
        self.resize(520, 680)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText("Search actions or keys (e.g. reject, Z, mod+z)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        lay.addWidget(self.search)
        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Action", "Keys"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.NoSelection)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(False)
        lay.addWidget(self.tree, 1)
        self.no_match = QLabel("No shortcuts match", self)
        self.no_match.setObjectName("dim")
        self.no_match.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.no_match.hide()
        lay.addWidget(self.no_match)
        self._rows: list[tuple[QTreeWidgetItem, ReferenceRow]] = []
        self._groups: list[QTreeWidgetItem] = []
        self._order: list[str] = []

    # -- building ------------------------------------------------------------------------

    def _ordered_groups(self) -> list[str]:
        active = [c for c in self.context_provider() if c in CONTEXT_TITLES]
        rest = [c for c in ALL_CONTEXTS if c not in active]
        return [*active, *rest, EVERYWHERE]

    def _rows_for(self, group: str) -> list[ReferenceRow]:
        rows = []
        everywhere = frozenset(ALL_CONTEXTS)
        for a in self.registry.actions():
            if not a.chords:
                continue
            is_everywhere = a.contexts >= everywhere or (a.id in self.registry.global_actions
                                                         and not a.contexts)
            if group == EVERYWHERE:
                if not is_everywhere:
                    continue
            elif is_everywhere or group not in a.contexts:
                continue
            rows.append(self._row(a, CONTEXT_TITLES.get(group, EVERYWHERE)))
        return rows

    @staticmethod
    def _row(a: Action, group_title: str) -> ReferenceRow:
        spellings: set[str] = set()
        for ch in a.chords:
            spellings |= _spellings(ch)
        text = " | ".join([a.title.lower(), a.group.lower(), group_title.lower(), *sorted(spellings)])
        bare = frozenset(n for ch in a.chords if not (ch.mod or ch.shift or ch.alt or ch.meta)
                         for n in _key_names(ch.key))
        return ReferenceRow(a.id, a.title, a.shortcut_label(), group_title, text, bare)

    def rebuild(self) -> None:
        self.tree.clear()
        self._rows.clear()
        self._groups.clear()
        self._order = []
        bold = self.tree.font()
        bold.setBold(True)
        for ctx in self._ordered_groups():
            rows = self._rows_for(ctx)
            if not rows:
                continue
            title = CONTEXT_TITLES.get(ctx, EVERYWHERE)
            self._order.append(title)
            head = QTreeWidgetItem([title, ""])
            head.setFont(0, bold)
            head.setForeground(0, QBrush(QColor(theme.ACCENT)))
            head.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(head)
            self._groups.append(head)
            for row in rows:
                item = QTreeWidgetItem(head, [row.title, row.keys])
                item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._rows.append((item, row))
            head.setExpanded(True)
        self._apply_filter(self.search.text())

    def refresh(self) -> None:
        """Re-order for the active view (only while shown)."""
        if self.isVisible():
            self.rebuild()

    # -- filtering -----------------------------------------------------------------------

    @staticmethod
    def matches(row: ReferenceRow, query: str) -> bool:
        q = query.strip().lower()
        if not q:
            return True
        if len(q) == 1:
            return q in row.bare_keys
        return q in row.search_text

    def _apply_filter(self, text: str) -> None:
        any_visible = False
        for head in self._groups:
            visible_children = 0
            for i in range(head.childCount()):
                child = head.child(i)
                row = next(r for it, r in self._rows if it is child)
                show = self.matches(row, text)
                child.setHidden(not show)
                visible_children += show
            head.setHidden(visible_children == 0)
            any_visible |= visible_children > 0
        self.no_match.setVisible(not any_visible)
        self.tree.setVisible(any_visible)

    def visible_rows(self) -> list[ReferenceRow]:
        return [row for item, row in self._rows if not item.isHidden() and not item.parent().isHidden()]

    def group_order(self) -> list[str]:
        return list(self._order)

    # -- window --------------------------------------------------------------------------

    def open(self) -> None:
        self.rebuild()
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
        self.search.selectAll()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            if self.search.text():
                self.search.clear()
            else:
                self.close()
            return
        super().keyPressEvent(event)

