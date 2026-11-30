"""A short message over the photo area, used while the status bar is hidden (research H10)."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QWidget

from laica.ui import theme

FADE_MS = 300


class Toast(QLabel):
    """Rounded label at the top centre of its parent; never takes focus or mouse input."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            f"background: rgba(20, 21, 23, 220); color: {theme.TEXT}; border: 1px solid {theme.BORDER};"
            "border-radius: 8px; padding: 6px 14px;"
        )
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(1.0)
        self.setGraphicsEffect(self._effect)
        self._fade = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade.setDuration(FADE_MS)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._on_faded)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start_fade)
        self.hide()

    def show_message(self, text: str, ms: int = 1500) -> None:
        self.setText(text)
        self.adjustSize()
        parent = self.parentWidget()
        assert parent is not None
        self.move(max(0, (parent.width() - self.width()) // 2), 16)
        self._fade.stop()
        self._effect.setOpacity(1.0)
        self.show()
        self.raise_()
        self._timer.start(ms)

    def _start_fade(self) -> None:
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_faded(self) -> None:
        if self._effect.opacity() <= 0.01:
            self.hide()
