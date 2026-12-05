"""The "?" / F1 shortcut overview: every registered action, grouped by context."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from laica.ui import theme
from laica.ui.shortcuts import ALL_CONTEXTS, CONTEXT_TITLES, ActionRegistry


class ShortcutOverlay(QWidget):
    """A translucent sheet over the main window; any key or click closes it."""

    def __init__(self, registry: ActionRegistry, parent: QWidget) -> None:
        super().__init__(parent)
        self.registry = registry
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(48, 40, 48, 40)
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        outer.addWidget(self._scroll)
        self.hide()

    def _reference_hint(self) -> str:
        """Points to the full, searchable list (FR-008)."""
        try:
            label = self.registry.action("help.reference").shortcut_label()
        except KeyError:
            return ""
        return f"  ·  Full list and search: Help ▸ Keyboard Shortcuts ({label})"

    def rebuild(self) -> None:
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        grid = QGridLayout(content)
        grid.setHorizontalSpacing(48)
        grid.setVerticalSpacing(4)
        title = QLabel("Keyboard shortcuts")
        title.setStyleSheet("font-size: 20px; font-weight: 600;")
        grid.addWidget(title, 0, 0, 1, 4)
        hint = QLabel("Press any key to close" + self._reference_hint())
        hint.setObjectName("dim")
        grid.addWidget(hint, 1, 0, 1, 4)
        col_rows = [3, 3]
        for i, ctx in enumerate(ALL_CONTEXTS):
            actions = [a for a in self.registry.actions() if ctx in a.contexts]
            if not actions:
                continue
            col = (i % 2) * 2
            row = col_rows[i % 2]
            head = QLabel(CONTEXT_TITLES[ctx])
            head.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 600; margin-top: 12px;")
            grid.addWidget(head, row, col, 1, 2)
            row += 1
            for a in actions:
                keys = QLabel(a.shortcut_label())
                keys.setStyleSheet(
                    f"background: {theme.SURFACE_HI}; border-radius: 4px; padding: 1px 6px;"
                    "font-family: monospace;"
                )
                keys.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                grid.addWidget(keys, row, col)
                grid.addWidget(QLabel(a.title), row, col + 1)
                row += 1
            col_rows[i % 2] = row
        grid.setRowStretch(max(col_rows) + 1, 1)
        self._scroll.setWidget(content)

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            return
        self.rebuild()
        parent = self.parentWidget()
        assert parent is not None
        self.setGeometry(parent.rect())
        self.show()
        self.raise_()
        self.setFocus()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(10, 11, 12, 230))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        self.hide()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.hide()
