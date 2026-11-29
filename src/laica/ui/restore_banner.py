"""Moved-folder prompt (FR-017b/c): a slim banner that never blocks culling."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from laica.core.models import SessionMatch
from laica.ui.shortcuts import IS_MAC


class RestoreBanner(QFrame):
    restore_requested = Signal()
    fresh_requested = Signal()
    dismissed = Signal()

    def __init__(self, match: SessionMatch, item_count: int) -> None:
        super().__init__()
        self.match = match
        self.setObjectName("banner")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 8, 8)
        lay.setSpacing(10)
        when = match.source_updated_at.astimezone().strftime("%Y-%m-%d %H:%M") if match.source_updated_at else ""
        text = (
            f"<b>These photos were culled before.</b> {len(match.matched)} of {item_count} match the "
            f"session at <i>{match.source_folder}</i>{f' (last changed {when})' if when else ''}. "
            "Restore its marks and ratings?"
        )
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.label, 1)
        mod = "⌘" if IS_MAC else "Ctrl+"
        shift = "⇧" if IS_MAC else "Shift+"
        self.restore_button = QPushButton(f"Restore  {mod}R")
        self.restore_button.setDefault(True)
        self.fresh_button = QPushButton(f"Start fresh  {mod}{shift}R")
        close = QPushButton("✕")
        close.setFlat(True)
        close.setFixedWidth(28)
        close.setToolTip("Decide later (Esc)")
        for b in (self.restore_button, self.fresh_button, close):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            lay.addWidget(b)
        self.restore_button.clicked.connect(self.restore_requested)
        self.fresh_button.clicked.connect(self.fresh_requested)
        close.clicked.connect(self.dismissed)

    def has_focus_within(self) -> bool:
        from PySide6.QtWidgets import QApplication

        w = QApplication.focusWidget()
        while w is not None:
            if w is self:
                return True
            w = w.parentWidget()
        return False
