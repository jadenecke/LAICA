"""The export part of the Finish overview (feature 009, from feature 003's export overview).

Shows the export folder, every sub-folder that will be created or added to, with its final name,
photo count and size, and — when a folder is expanded — each photo's final file names
(contracts/finish-overview.md, Layout 2). It plans and moves nothing itself: the Finish dialog
builds the plan and hands it to ``show``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from laica.core.export import SINGLES, ExportPlan
from laica.ui import theme
from laica.ui.removal_panel import human_size

GroupIdsRole = Qt.ItemDataRole.UserRole + 1

HOW_IT_WORKS = (
    "Kept photos are moved — with their RAW, JPG and sidecar files — into one folder per group of "
    "two or more photos; photos that are alone in their group go into “Singles”. With “Add date and "
    "number” on, each exported file is named <date>_<number>_<original name>, numbered in shooting "
    "order and continuing after the highest number already in the export folder; files in the shoot "
    "folder keep their names. Nothing is ever overwritten. Moves to another drive are copied, "
    "checked and only then removed from the source."
)


class ExportPanel(QWidget):
    """Export folder, folder tree with final names, the name switch."""

    changed = Signal()  # the target or the name switch changed: plan again

    def __init__(self, target: Path, rename_group: Callable[[str, str], None], prefix: bool,
                 flat: bool = False) -> None:
        super().__init__()
        self.target = target
        self._rename_group = rename_group
        self._rebuilding = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        row = QHBoxLayout()
        row.addWidget(QLabel("Export folder"))
        self.target_edit = QLineEdit(str(target))
        self.target_edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # keys go to the folder list first
        self.target_edit.editingFinished.connect(lambda: self.set_target(Path(self.target_edit.text()).expanduser()))
        row.addWidget(self.target_edit, 1)
        self.choose_button = QPushButton("Choose…")
        self.choose_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.choose_button.clicked.connect(self.choose_target)
        row.addWidget(self.choose_button)
        lay.addLayout(row)

        self.problem_label = QLabel()
        self.problem_label.setWordWrap(True)
        self.problem_label.setStyleSheet(f"color: {theme.REJECT};")
        self.problem_label.hide()
        lay.addWidget(self.problem_label)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Folder / photo", "Photos", "Size", "Note"])
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                  | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.tree.itemChanged.connect(self._on_item_changed)
        lay.addWidget(self.tree, 1)

        self.prefix_box = QCheckBox("Add date and number to file names  (Alt+N)")
        self.prefix_box.setChecked(prefix)
        self.prefix_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.prefix_box.toggled.connect(lambda _on: self.changed.emit())
        lay.addWidget(self.prefix_box)
        # Feature 017: no group or stack sub-folders
        self.flat_box = QCheckBox("All into one folder (no folder per group)  (Alt+F)")
        self.flat_box.setChecked(flat)
        self.flat_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.flat_box.toggled.connect(lambda _on: self.changed.emit())
        lay.addWidget(self.flat_box)
        self.extras_label = QLabel()  # feature 017: cropped images and sidecars the export writes
        self.extras_label.setObjectName("dim")
        self.extras_label.hide()
        lay.addWidget(self.extras_label)

        self.how = QLabel(HOW_IT_WORKS + "  F2 renames the selected folder (and its group).")
        self.how.setObjectName("dim")
        self.how.setWordWrap(True)
        lay.addWidget(self.how)

    @property
    def prefix(self) -> bool:
        return self.prefix_box.isChecked()

    @property
    def flat(self) -> bool:
        return self.flat_box.isChecked()

    def toggle_flat(self) -> None:
        if self.isEnabled():
            self.flat_box.toggle()

    # -- target --------------------------------------------------------------------------

    def set_target(self, target: Path) -> None:
        if not self.isEnabled():
            return
        self.target = target
        if self.target_edit.text() != str(target):
            self.target_edit.setText(str(target))
        self.changed.emit()

    def choose_target(self) -> None:
        if not self.isEnabled():
            return
        start = str(self.target if self.target.exists() else self.target.parent)
        folder = QFileDialog.getExistingDirectory(self, "Export folder", start)
        if folder:
            self.set_target(Path(folder))

    def toggle_prefix(self) -> None:
        if self.isEnabled():
            self.prefix_box.toggle()

    # -- tree ----------------------------------------------------------------------------

    def show_plan(self, plan: ExportPlan | None, problems: list[str]) -> None:
        self._rebuilding = True
        expanded = {top.text(0) for top in self._tops() if top.isExpanded()}
        self.tree.clear()
        if plan is not None:
            for folder in plan.folders:
                notes = []
                if folder.exists:
                    notes.append("adds to existing folder")
                if folder.renamed:
                    notes.append("renamed: name already used")
                shown = folder.name or f"{self.target.name} (the export folder itself)"
                node = QTreeWidgetItem([shown, str(len(folder.entries)), human_size(folder.size_bytes),
                                        ", ".join(notes)])
                node.setData(0, GroupIdsRole, list(folder.group_ids))
                flags = node.flags()
                if folder.name not in (SINGLES, "") and folder.group_ids:
                    flags |= Qt.ItemFlag.ItemIsEditable
                node.setFlags(flags)
                subs: dict[str, QTreeWidgetItem] = {}
                for sub, n, size in folder.stack_folders:  # feature 004: a sub-folder per stack
                    child = QTreeWidgetItem([sub, str(n), human_size(size), "stack"])
                    child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    node.addChild(child)
                    subs[sub] = child
                for e in folder.entries:  # each photo with its final file names
                    names = (*e.target_names, *(x.name for x in e.extras))
                    note = "; ".join((e.display_name, *e.notes))
                    leaf = QTreeWidgetItem(["   ".join(names), "", human_size(e.size_bytes + e.extra_bytes), note])
                    leaf.setFlags(leaf.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    leaf.setToolTip(0, "\n".join(names))
                    subs.get(e.stack_folder or "", node).addChild(leaf)
                self.tree.addTopLevelItem(node)
                node.setExpanded(folder.name in expanded)
            if (first := self.tree.topLevelItem(0)) is not None:
                self.tree.setCurrentItem(first)
        self._rebuilding = False
        pngs = plan.extras_count("jpg") if plan is not None else 0
        xmps = plan.extras_count("xmp") if plan is not None else 0
        if pngs or xmps:
            self.extras_label.setText(
                f"Also written: {pngs} cropped image{'s' if pngs != 1 else ''} (≈ {human_size(plan.extra_bytes)})"
                f", {xmps} crop sidecar{'s' if xmps != 1 else ''} for RAW files" if plan is not None else "")
        self.extras_label.setVisible(bool(pngs or xmps))
        self.problem_label.setText("\n".join(problems))
        self.problem_label.setVisible(bool(problems))

    def _tops(self) -> list[QTreeWidgetItem]:
        items = (self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount()))
        return [it for it in items if it is not None]

    def folder_names(self) -> list[str]:
        return [top.text(0) for top in self._tops()]

    # -- rename (F2) ---------------------------------------------------------------------

    def rename_current(self) -> None:
        item = self.tree.currentItem()
        if self.isEnabled() and item is not None and item.flags() & Qt.ItemFlag.ItemIsEditable:
            self.tree.setFocus()
            self.tree.editItem(item, 0)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._rebuilding or column != 0 or item.parent() is not None:
            return
        ids = item.data(0, GroupIdsRole) or []
        name = item.text(0).strip()
        if ids and name:
            self._rename_group(str(ids[0]), name)
        QTimer.singleShot(0, self.changed.emit)  # not while the tree is still handling this item
