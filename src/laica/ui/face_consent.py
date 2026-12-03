"""One-time explanation before the first face analysis (feature 005, FR-018a,
contracts/privacy-and-deletion.md rule 2). Enter allows, Escape declines (native dialog keys)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

EXPLANATION = (
    "<h3>Find the people in your photos?</h3>"
    "<p>LAICA can find faces in your photos, group faces that look alike, and recognise people "
    "you have named before — so you can show only the photos of a person.</p>"
    "<ul>"
    "<li>Everything happens <b>only on this computer</b>. Nothing is uploaded, and no internet "
    "connection is used.</li>"
    "<li>LAICA stores, in its own data folder (never in your photo folders): the names you give, "
    "a numeric description of each face (no pictures of the faces for the names you keep), and "
    "small face thumbnails of the open folders.</li>"
    "<li>You can delete a person, the faces of a folder, or all people data at any time "
    "(People menu or Settings), and switch face recognition off in the Settings.</li>"
    "</ul>"
    "<p>Photos of other people may be personal data; please respect their wishes.</p>"
)


class FaceConsentDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Face recognition")
        self.setModal(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        text = QLabel(EXPLANATION)
        text.setWordWrap(True)
        text.setTextFormat(Qt.TextFormat.RichText)
        text.setMinimumWidth(460)
        lay.addWidget(text)
        row = QHBoxLayout()
        row.addStretch(1)
        self.decline_button = QPushButton("Don't analyse faces  Esc")
        self.decline_button.clicked.connect(self.reject)
        self.allow_button = QPushButton("Allow  Enter")
        self.allow_button.setDefault(True)
        self.allow_button.clicked.connect(self.accept)
        row.addWidget(self.decline_button)
        row.addWidget(self.allow_button)
        lay.addLayout(row)
