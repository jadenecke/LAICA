"""Delete all LAICA data (reset): the files LAICA created, a warning, and a typed confirmation."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from laica.platform import app_files


def files_tree(files: list[app_files.AppFile]) -> QTreeWidget:
    """What LAICA created (and anything else found in its folders), with sizes and places."""
    tree = QTreeWidget()
    tree.setColumnCount(3)
    tree.setHeaderLabels(["", "Size", "Location"])
    tree.setRootIsDecorated(False)
    tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)  # the file name at the end stays visible
    for f in files:
        row = QTreeWidgetItem([f.title, app_files.human_size(f.size), str(f.path)])
        row.setToolTip(0, f.description)
        row.setToolTip(2, str(f.path))
        tree.addTopLevelItem(row)
    tree.resizeColumnToContents(0)
    tree.resizeColumnToContents(1)
    return tree


class ResetDialog(QDialog):
    """Lists what is deleted; the Delete button works only after typing the confirmation word."""

    shortcut_context = None  # a text field: its keys are typed, not shortcuts

    def __init__(self, parent: QWidget | None, files: list[app_files.AppFile]) -> None:
        super().__init__(parent)
        self.setWindowTitle("Delete all LAICA data")
        self.setModal(True)
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        warning = QLabel(
            "<b>This deletes everything LAICA has stored on this computer</b> and closes LAICA: the "
            "decisions, ratings, groups and names of every folder, the analysis, the face data and "
            "named people, all settings and keyboard shortcuts, and the caches. Your photos are not "
            "touched. This cannot be undone.")
        warning.setWordWrap(True)
        lay.addWidget(warning)
        ours = [f for f in files if f.ours]
        lay.addWidget(files_tree(ours))
        others = [f for f in files if not f.ours]
        if others:
            note = QLabel(f"{len(others)} other item(s) in LAICA's folders were not created by LAICA and are kept.")
            note.setObjectName("dim")
            note.setWordWrap(True)
            lay.addWidget(note)
        anon = QLabel("Anonymous datasets are stored where you saved them and are not deleted here.")
        anon.setObjectName("dim")
        anon.setWordWrap(True)
        lay.addWidget(anon)
        models = [f for f in ours if f.model]
        self.keep_models = QCheckBox(
            f"Keep the downloaded AI models ({app_files.human_size(sum(f.size for f in models))})")
        self.keep_models.setVisible(bool(models))
        lay.addWidget(self.keep_models)
        lay.addWidget(QLabel(f"Type <b>{app_files.CONFIRM_WORD}</b> to delete:"))
        self.word = QLineEdit()
        self.word.setPlaceholderText(app_files.CONFIRM_WORD)
        lay.addWidget(self.word)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.delete_button = QPushButton("Delete all LAICA data")
        self.delete_button.setEnabled(False)
        buttons.addButton(self.delete_button, QDialogButtonBox.ButtonRole.DestructiveRole)
        self.delete_button.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.word.textChanged.connect(lambda t: self.delete_button.setEnabled(self.confirmed(t)))
        self.word.setFocus()

    @staticmethod
    def confirmed(text: str) -> bool:
        return text.strip().lower() == app_files.CONFIRM_WORD

    @property
    def typed(self) -> str:
        return self.word.text()
