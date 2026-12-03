"""Quick Start and About windows (US1, FR-006, FR-007)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTextBrowser, QVBoxLayout, QWidget

from laica.ui import help_content
from laica.ui.shortcuts import ActionRegistry


class QuickStartDialog(QDialog):
    """Non-modal: it can stay open next to the photos."""

    def __init__(self, registry: ActionRegistry, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Quick Start — LAICA")
        self.setModal(False)
        self.resize(560, 640)
        lay = QVBoxLayout(self)
        self.browser = QTextBrowser(self)
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.browser.setHtml(help_content.render_quick_start(registry))
        lay.addWidget(self.browser)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        lay.addWidget(buttons)


class AboutDialog(QDialog):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("About LAICA")
        lay = QVBoxLayout(self)
        self.label = QLabel(help_content.about_html(), self)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        licences = buttons.addButton("Licences…", QDialogButtonBox.ButtonRole.ActionRole)
        licences.clicked.connect(self.show_licences)
        buttons.rejected.connect(self.close)
        lay.addWidget(buttons)

    def text(self) -> str:
        return self.label.text()

    def show_licences(self) -> None:
        """The licence texts shipped with LAICA (feature 005, contracts/licenses.md)."""
        from PySide6.QtWidgets import QComboBox, QPlainTextEdit

        texts = help_content.licence_texts()
        dialog = QDialog(self)
        dialog.setWindowTitle("Licences")
        dialog.resize(720, 560)
        v = QVBoxLayout(dialog)
        pick = QComboBox()
        pick.addItems(list(texts))
        view = QPlainTextEdit()
        view.setReadOnly(True)
        pick.currentTextChanged.connect(lambda name: view.setPlainText(texts.get(name, "")))
        view.setPlainText(next(iter(texts.values()), ""))
        v.addWidget(pick)
        v.addWidget(view, 1)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(dialog.close)
        v.addWidget(close)
        self.licences_dialog = dialog
        dialog.open()
